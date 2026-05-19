# Address Matching Service: Python vs Rust Benchmark

**Goal:** Build identical address-matching HTTP services in Python and Rust using a field-weighted scoring algorithm, package both with Bazel, benchmark them rigorously, and document the tradeoffs.

**Portfolio framing:** demonstrate Rust + Bazel competence and engineering judgment about perf tradeoffs. The matching algorithm intentionally mirrors a real production system.

---

## 1. API Contract (identical for both services)

### `POST /match`

**Request:**
```json
{
  "query": "123 Main St, Apt 4, New York NY 10001",
  "candidates": [
    "123 Main Street Apartment 4, New York, NY 10001",
    "456 Broadway, NYC",
    "..."
  ]
}
```

**Response:**
```json
{
  "best_match": "123 Main Street Apartment 4, New York, NY 10001",
  "best_score": 0.95,
  "best_band": "HIGH",
  "all_scores": [
    {
      "candidate": "...",
      "score": 0.95,
      "band": "HIGH",
      "field_matches": {
        "house_number": true,
        "street": true,
        "unit": true,
        "city": true,
        "state": true,
        "zip": true
      }
    }
  ]
}
```

### `GET /health` → `200 OK`

---

## 2. Matching Algorithm (MUST be identical across both implementations)

### Step 1: Parse the address into structured fields

Both query and each candidate are parsed into:
```
{
  house_number: Option<String>,
  street: Option<String>,
  unit: Option<String>,
  city: Option<String>,
  state: Option<String>,   // normalized to 2-letter code
  zip: Option<String>,     // first 5 digits only
}
```

**Parser approach (roll our own, identical in both languages):**

Apply in order, each step consumes matched substring from the input:

1. **ZIP:** regex `\b(\d{5})(?:-\d{4})?\b` near end of string → capture first 5 digits
2. **State:** match against lookup table of both 2-letter codes (`NY`, `NJ`, ...) and full names (`New York`, `New Jersey`, ...) → normalize to 2-letter code
3. **Unit:** regex `(?i)(?:apt|apartment|unit|suite|ste|#)\s*([a-z0-9]+)` → capture the identifier
4. **House number:** first standalone numeric token at start of remaining string (regex `^\s*(\d+[a-z]?)`)
5. **Street:** everything between house number and the next comma (or end if no comma)
6. **City:** everything after the street's comma, before the state

Anything that can't be parsed → that field is `None`. Tolerate incomplete parses.

### Step 2: Normalize each field for comparison

Per field:
- Lowercase
- Strip punctuation: `.`, `,`, `#`
- Expand whole-word street-type abbreviations: `st`→`street`, `ave`→`avenue`, `blvd`→`boulevard`, `rd`→`road`, `dr`→`drive`, `ln`→`lane`, `ct`→`court`, `pl`→`place`, `n`→`north`, `s`→`south`, `e`→`east`, `w`→`west`
- Collapse whitespace runs to single space, trim

State is normalized to its 2-letter code during parsing. ZIP is normalized to first 5 digits.

### Step 3: Score each candidate against the query

Compare query field vs candidate field. **Exact equality after normalization** awards full points for that field. No match → 0 for that field. If either side is `None` for a field, that field scores 0.

| Field | Points if match |
|---|---|
| `house_number` | 25 |
| `street` | 30 |
| `zip` | 15 |
| `city` | 15 |
| `state` | 10 |
| `unit` | 5 |
| **Total possible** | **100** |

`score = points_awarded / 100`

### Step 4: Band

- `score >= 0.85` → `HIGH`
- `0.50 <= score < 0.85` → `MEDIUM`
- `score < 0.50` → `LOW`

### Step 5: Best match

Candidate with highest score. Ties broken by first occurrence in the input list.

---

## 3. Tech Stack

**Python service:**
- FastAPI (HTTP framework)
- `uvicorn` (ASGI server)
- `pydantic` for all structured types (request/response models, parsed `Address`, scoring results). Already a transitive dep of FastAPI; we use it directly rather than `dataclass` / `TypedDict`.
- Standard library `re` for parsing. No fuzzy-match libs.
- `pytest` for unit tests

**Rust service:**
- `axum` (HTTP framework)
- `tokio` (async runtime)
- `regex` crate for parsing
- `serde` / `serde_json` for JSON

**Build:**
- Bazel with **bzlmod** (`MODULE.bazel`), NOT legacy `WORKSPACE`
- `rules_python` for Python
- `rules_rust` with `crate_universe` for Rust deps

**Deliberate choice — no fuzzy-match libraries:** The matching uses exact equality on normalized fields, not Jaro-Winkler or similar. This (a) mirrors the Healthfirst production approach, (b) makes the Rust and Python implementations bit-identical, and (c) keeps the dependency surface small. Discuss this as a deliberate engineering choice in the writeup.

---

## 4. Repo Layout

```
/
├── MODULE.bazel
├── .bazelrc
├── BUILD.bazel
├── README.md
├── SPEC.md
├── BENCHMARKS.md
├── services/
│   ├── python/
│   │   ├── BUILD.bazel
│   │   ├── main.py           # FastAPI app
│   │   ├── matcher.py        # parse + score logic
│   │   └── test_matcher.py
│   └── rust/
│       ├── BUILD.bazel
│       ├── Cargo.toml
│       ├── src/
│       │   ├── main.rs       # axum server
│       │   ├── matcher.rs    # parse + score logic
│       │   └── lib.rs
├── fixtures/
│   ├── correctness.json      # shared test cases — both services must agree
│   └── benchmark.json        # generated dataset for benchmarking
├── bench/
│   ├── BUILD.bazel
│   ├── run_bench.sh
│   └── analyze.py            # parses oha output, generates charts
└── tools/
    └── generate_fixtures.py  # synthesizes realistic address variants
```

---

## 5. Bazel Targets

- `bazel build //services/python:server`
- `bazel build //services/rust:server`
- `bazel run //services/python:server` (starts on `:8001`)
- `bazel run //services/rust:server` (starts on `:8002`)
- `bazel test //...` — Python unit tests, Rust unit tests, and cross-language correctness suite
- `bazel run //bench:compare` — runs the full benchmark harness

---

## 6. Correctness Suite

`fixtures/correctness.json` — at least 30 cases of the form:
```json
{
  "name": "abbreviation_expansion",
  "query": "123 Main St, NYC, NY 10001",
  "candidates": ["123 Main Street, New York, NY 10001"],
  "expected_best": "123 Main Street, New York, NY 10001",
  "expected_score": 0.85,
  "expected_band": "HIGH"
}
```

Cases must cover:
- Exact match (1.0)
- Abbreviation differences only (`St` ↔ `Street`)
- Different state representations (`NY` ↔ `New York`)
- ZIP with vs without +4 suffix
- Punctuation/whitespace variation
- Missing unit number on one side
- Wrong house number, everything else matches (boundary between MEDIUM and HIGH)
- Same street, wrong city/zip (LOW band)
- Completely unrelated addresses
- Unparseable input (graceful degradation)

A Bazel test target loads this file and runs **both** services' matching logic against it, asserting:
- Identical `best_match`
- Identical `best_band`
- Identical `best_score` (exact equality — scores come from a fixed integer point pool, no float drift)
- Identical `field_matches` flags

---

## 7. Benchmark Methodology

### Dataset
`tools/generate_fixtures.py` synthesizes 10,000 US-style addresses with realistic variation: abbreviation differences, missing units, state name vs code, reordered tokens. Seeded RNG for reproducibility.

### Workloads
- **A:** 1 query vs 10 candidates per request, 10,000 requests
- **B:** 1 query vs 100 candidates per request, 1,000 requests
- **C:** 1 query vs 1,000 candidates per request, 100 requests

### Procedure
1. Build both services in release mode (`bazel build -c opt //...`)
2. Start service, warm up with 500 requests
3. Run workload using `oha` at concurrency 50
4. Measure peak RSS by polling `ps -o rss= -p <pid>` every 100ms during the run
5. Repeat each workload 3 times, report **median**
6. Same machine, no other heavy processes running

### Metrics
- Throughput (req/s)
- Latency: p50, p95, p99
- Peak RSS (MB)
- CPU utilization

---

## 8. Writeup (`BENCHMARKS.md`)

Must include:
- Hardware: CPU model, core count, RAM, OS
- Methodology summary
- Results table: 3 workloads × 2 services × 4 metrics
- At least one chart (latency distribution or throughput bar chart) — `matplotlib`
- **Honest discussion:**
  - Where Rust wins (likely: tail latencies under load, memory footprint, throughput at high concurrency)
  - Where Python is "good enough" (likely: simple low-fanout requests where most time is HTTP overhead)
  - **The work breakdown:** unlike a benchmark that delegates the hot path to a C extension, this algorithm runs entirely in user-written Python vs user-written Rust code (regex + dict lookups + string compare). The perf delta is a genuine language/runtime comparison, not a library comparison.
  - What changes with: batching, GIL-bound concurrency, larger candidate fan-out, structured input that skips parsing
  - When you'd pick each in production

---

## 9. Out of Scope (do NOT do these)

- `rules_oci` (we use plain Dockerfiles, see §9a)
- Custom Bazel rules
- Remote caching
- TLS / auth
- gRPC
- Real address datasets (USPS, OpenAddresses)
- P.O. Box parsing
- International address formats
- Frontend / dashboard

## 9a. Docker (in scope)

Anyone cloning the repo must be able to run **one command** and have both services up. Target audience: reviewers without Rust, Python, or Bazel installed.

- `services/python/Dockerfile` and `services/rust/Dockerfile`, plus a `docker-compose.yml` at repo root.
- `docker compose up` brings up Python on `:8001` and Rust on `:8002`.
- Images use **native tooling** (cargo, pip/uv) inside the container, not Bazel. Bazel stays the local dev / correctness-test build path; the container build is the shipping path. This keeps images small and avoids dragging Bazel + JDK into the runtime image.
- **Multi-stage builds.** Rust: `rust:slim` builder, then a slim runtime (`debian:bookworm-slim` or `gcr.io/distroless/cc-debian12`) with just the release binary. Python: `python:3.12-slim` for both stages, install deps in builder, copy app into runtime.
- Pin base image tags to a specific digest or minor version. No `latest`.
- **Smallest realistic image, not smallest possible.** Aim for under ~100 MB Rust runtime and under ~200 MB Python runtime. Do not chase distroless / Alpine / static-musl tricks if they cost clarity or build reliability.
- **Dockerfiles must be readable in 30 seconds.** No clever one-liners that pack five steps into a single `RUN` with `&&` chains beyond what's needed for layer hygiene. Comment only when a step would surprise a reader (e.g. a workaround for a known image quirk).
- `.dockerignore` excludes `target/`, `__pycache__/`, `.venv/`, `bazel-*`, `.git/`, fixtures not needed at runtime.

---

## 10. Definition of Done

- [ ] Both services build with Bazel
- [ ] `bazel test //...` passes (unit + correctness)
- [ ] Both services run locally and respond to `curl`
- [ ] `docker compose up` from a clean clone brings both services up; both respond to `curl` on their ports
- [ ] `BENCHMARKS.md` has real numbers, methodology, at least one chart
- [ ] `README.md` explains setup and reproduction steps (Docker path is the default; Bazel path is documented for contributors)
- [ ] Repo pushable to GitHub

---

## 11. Implementation Order (CRITICAL — follow this)

This phasing ensures a shippable artifact at every checkpoint. If you run out of time, stop and document the rest as "future work."

1. **Bazel skeleton:** `MODULE.bazel` with `rules_python` and `rules_rust`. Hello-world targets in both. Verify `bazel test //...` works on a trivial test.
2. **Python parser + scorer:** `matcher.py` with parse + normalize + score functions. Unit tests for each.
3. **Rust parser + scorer:** `matcher.rs` with same functions. `#[cfg(test)]` unit tests.
4. **Correctness fixtures:** Write `fixtures/correctness.json`, write a Bazel test that runs both matchers against it and asserts agreement (exact score equality).
5. **Python HTTP layer:** FastAPI app wrapping the matcher.
6. **Rust HTTP layer:** axum app wrapping the matcher.
7. **Fixture generator:** `tools/generate_fixtures.py` for benchmark dataset.
8. **Benchmark harness:** `bench/run_bench.sh` using `oha`, `bench/analyze.py` for charts.
9. **`BENCHMARKS.md`** writeup.

---

## 12. Risk Notes

- **Bazel + rules_rust can eat time.** Use `crate_universe` for external Rust deps. If `rules_rust` setup eats >90 minutes, fall back to plain `cargo` for Rust and document Bazel integration as in-progress. The Python side and perf story still stand.
- **Use `bzlmod` (MODULE.bazel), not legacy WORKSPACE.** Old docs will mislead.
- **Release builds matter.** `bazel build -c opt` for Rust. Debug-mode Rust is slower than Python and would invalidate the benchmark.
- **Parser must be deterministic and identical.** When in doubt, write the regex once and copy it byte-for-byte into both languages. Parser divergence will surface as correctness-suite failures — resolve by making the parsers match, not by loosening the test.
- **Warm up before measuring.** First requests include JIT/connection/allocator warmup that distorts results.