# address-matcher

Two HTTP services, one in Python (FastAPI) and one in Rust (axum), that
implement an **identical** field-weighted address-matching algorithm.
Built with Bazel (bzlmod) and benchmarked head-to-head. The matching
algorithm intentionally mirrors a real production system.

- **Algorithm:** parse the address into structured fields (house number,
  street, unit, city, state, zip), normalize, score each candidate
  against the query with a fixed integer point pool (100 total),
  bucket the score into HIGH/MEDIUM/LOW.
- **Same answer in both languages:** the cross-language correctness
  test asserts byte-identical JSON responses across implementations on
  every fixture. See [SPEC.md](SPEC.md) for the algorithm and
  [BENCHMARKS.md](BENCHMARKS.md) for the perf writeup.

## Quickstart (Docker)

This is the path for anyone who just wants to run the services.
No Bazel, Python, or Rust installation needed.

```sh
docker compose up
```

Python service on `:8001`, Rust service on `:8002`.

```sh
curl http://localhost:8001/health
curl http://localhost:8002/health

curl -X POST http://localhost:8001/match \
  -H 'content-type: application/json' \
  -d '{"query":"123 Main St, Brooklyn, NY 11201",
       "candidates":["123 Main Street, Brooklyn, NY 11201",
                     "456 Other Ave, Newark, NJ 07102"]}'
```

Response:
```json
{
  "best_match": "123 Main Street, Brooklyn, NY 11201",
  "best_score": 0.95,
  "best_band": "HIGH",
  "all_scores": [
    {
      "candidate": "123 Main Street, Brooklyn, NY 11201",
      "score": 0.95,
      "band": "HIGH",
      "field_matches": {"house_number": true, "street": true, "unit": false, "city": true, "state": true, "zip": true}
    },
    ...
  ]
}
```

## API

`POST /match`

Body: `{"query": "<string>", "candidates": ["<string>", ...]}`.
Empty `candidates` returns `400`.

Response: the best-matching candidate, its score (float `points / 100`),
its band (`HIGH` if score >= 0.85, `MEDIUM` if >= 0.50, `LOW` otherwise),
and per-candidate scores with which fields matched.

`GET /health` returns `{"status": "ok"}`.

## Development (Bazel)

Bazel is the build for development, tests, and the cross-language
correctness suite. Docker is what ships.

```sh
brew install bazelisk uv             # bazelisk picks up .bazelversion
rustup install 1.82.0                # for Rust development
bazel test //...                     # python + rust unit tests + cross-lang test
bazel run //services/python:server   # serves on :8001
bazel run //services/rust:server     # serves on :8002
bazel build -c opt //services/rust:server   # release-mode build for benchmarks
```

## Benchmark

```sh
brew install oha jq                  # benchmark prerequisites
docker compose up -d                 # or use bazel-built release binaries
bazel run //tools:generate_fixtures -- --output $(pwd)/fixtures/benchmark.json
./bench/run_bench.sh                 # 3 workloads x 2 services x 3 runs
bazel run //bench:analyze            # writes bench/results_table.md + bench/latency_chart.png
```

See [BENCHMARKS.md](BENCHMARKS.md) for the writeup.

## Layout

```
services/python/        FastAPI service + matcher (pure functions)
services/rust/          axum service + matcher (byte-identical algorithm)
tests/correctness/      cross-language HTTP test
fixtures/               correctness fixtures + (generated) benchmark dataset
tools/                  benchmark fixture generator
bench/                  oha-driven benchmark harness + matplotlib analyzer
```
