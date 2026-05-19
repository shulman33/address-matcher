"""Parse oha JSON output, compute medians, emit markdown table + chart.

Reads bench/results/<service>_<workload>_run<n>.json files written by
run_bench.sh and writes:
- bench/results_table.md
- bench/latency_chart.png

Run after bench/run_bench.sh. Both files land at repo-relative paths
by default, regardless of cwd, so the same incantation works from
bazel run and from a plain shell.
"""

import argparse
import json
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

WORKLOADS = ["A", "B", "C"]
SERVICES = ["python", "rust"]
WORKLOAD_LABEL = {
    "A": "A: 10 candidates",
    "B": "B: 100 candidates",
    "C": "C: 1000 candidates",
}


def load_runs(results_dir: Path, service: str, workload: str) -> list[dict]:
    runs: list[dict] = []
    for path in sorted(results_dir.glob(f"{service}_{workload}_run*.json")):
        runs.append(json.loads(path.read_text()))
    return runs


def median_metrics(runs: list[dict]) -> dict[str, float]:
    rps = [r["summary"]["requestsPerSec"] for r in runs]
    p50 = [r["latencyPercentiles"]["p50"] for r in runs]
    p95 = [r["latencyPercentiles"]["p95"] for r in runs]
    p99 = [r["latencyPercentiles"]["p99"] for r in runs]
    return {
        "rps": statistics.median(rps),
        "p50_ms": statistics.median(p50) * 1000,
        "p95_ms": statistics.median(p95) * 1000,
        "p99_ms": statistics.median(p99) * 1000,
    }


def write_table(data: dict[str, dict[str, dict[str, float]]], out: Path) -> None:
    lines = [
        "| Workload | Service | req/s | p50 (ms) | p95 (ms) | p99 (ms) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for w in WORKLOADS:
        for service in SERVICES:
            m = data.get(service, {}).get(w)
            if m is None:
                continue
            lines.append(
                f"| {w} | {service} | {m['rps']:.1f} | "
                f"{m['p50_ms']:.2f} | {m['p95_ms']:.2f} | {m['p99_ms']:.2f} |"
            )
    out.write_text("\n".join(lines) + "\n")


def write_chart(data: dict[str, dict[str, dict[str, float]]], out: Path) -> None:
    metrics = [("p50_ms", "p50"), ("p95_ms", "p95"), ("p99_ms", "p99")]
    workloads_present = [
        w for w in WORKLOADS if all(w in data.get(s, {}) for s in SERVICES)
    ]
    if not workloads_present:
        print("not enough data for chart")
        return

    py_vals = [data["python"][w][m] for w in workloads_present for m, _ in metrics]
    rs_vals = [data["rust"][w][m] for w in workloads_present for m, _ in metrics]
    tick_labels = [
        f"{WORKLOAD_LABEL[w]}\n{label}"
        for w in workloads_present
        for _, label in metrics
    ]

    x = np.arange(len(tick_labels))
    width = 0.4

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.bar(x - width / 2, py_vals, width, label="Python (FastAPI)", color="#3776AB")
    ax.bar(x + width / 2, rs_vals, width, label="Rust (axum)", color="#CE422B")
    ax.set_xticks(x)
    ax.set_xticklabels(tick_labels, fontsize=9)
    ax.set_ylabel("Latency (ms)")
    ax.set_title(
        "Address-matcher latency: Python vs Rust\n"
        f"median of {len(load_runs(out.parent / 'results', 'python', 'A')) or '?'} runs, concurrency 50"
    )
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=120)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results-dir", type=Path)
    parser.add_argument("--chart", type=Path)
    parser.add_argument("--table", type=Path)
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    results_dir = args.results_dir or (repo_root / "bench" / "results")
    chart = args.chart or (repo_root / "bench" / "latency_chart.png")
    table = args.table or (repo_root / "bench" / "results_table.md")

    data: dict[str, dict[str, dict[str, float]]] = {s: {} for s in SERVICES}
    for service in SERVICES:
        for w in WORKLOADS:
            runs = load_runs(results_dir, service, w)
            if runs:
                data[service][w] = median_metrics(runs)

    if not any(data[s] for s in SERVICES):
        raise SystemExit(f"no run JSONs found under {results_dir}")

    write_table(data, table)
    print(f"wrote {table}")
    write_chart(data, chart)
    print(f"wrote {chart}")


if __name__ == "__main__":
    main()
