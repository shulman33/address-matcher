# Benchmarks: Python vs Rust address-matcher

Both services run the same field-weighted address-matching algorithm
specified in [SPEC.md](SPEC.md). Identical parser, normalizer, scoring
weights, band thresholds, and tie-break rule. The cross-language
correctness test (`bazel test //tests/correctness:cross_language`)
asserts byte-identical JSON responses between the two implementations
on every fixture, so this benchmark is comparing **work done in
user-written Python vs user-written Rust**, not library vs library.

## Hardware

- Apple M2 Max (8 performance + 4 efficiency cores, 12 total)
- 32 GB RAM
- macOS 15.6.1 (24G90)

## Methodology

1. Build both services in release mode. The Python service runs under
   uvicorn with a sync `def` handler (FastAPI threadpools sync handlers,
   so requests parallelize across cores until the GIL bites in the matcher
   itself). The Rust service runs under tokio + axum with scoring done
   inline in the handler.
2. Run both via `docker compose up` so the runtimes are isolated and
   reviewers can reproduce without installing Python or Rust toolchains.
3. Warm up each service with 500 POSTs (`bench/run_bench.sh` does this
   automatically).
4. Run three workloads at concurrency 50 using
   [`oha`](https://github.com/hatoo/oha):
   - **A:** 1 query vs **10** candidates per request, 10,000 requests
   - **B:** 1 query vs **100** candidates per request, 1,000 requests
   - **C:** 1 query vs **1,000** candidates per request, 100 requests
5. Repeat each workload 3 times; report the median across runs.

Reproduce:
```
brew install oha jq                    # prerequisites
docker compose up -d
bazel run //tools:generate_fixtures -- --output $(pwd)/fixtures/benchmark.json
./bench/run_bench.sh
bazel run //bench:analyze
```

## Results

(median of 3 runs, concurrency 50)

| Workload | Service | req/s | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---|---:|---:|---:|---:|
| A | python | 2726.1 | 17.65 | 26.02 | 30.98 |
| A | rust | 40847.3 | 1.17 | 1.75 | 2.13 |
| B | python | 660.4 | 72.87 | 98.09 | 180.70 |
| B | rust | 10671.2 | 4.44 | 7.24 | 9.58 |
| C | python | 74.4 | 436.33 | 1337.94 | 1343.24 |
| C | rust | 1105.9 | 32.75 | 86.85 | 89.57 |

![Latency p50/p95/p99 across workloads](bench/latency_chart.png)

## Discussion

### Where Rust wins

Across the board. Throughput is roughly **15x** Python's at every
workload (40,847 vs 2,726 req/s at A; 1,106 vs 74 at C). p50 latency
is **13-15x** lower (1.17 ms vs 17.65 ms at A). Tail latency tells the
same story scaled up: at workload C, Rust's p99 is 90 ms while Python's
p99 is 1,343 ms.

The consistency of the ratio across workloads (the gap doesn't blow up
at C) is the most informative result. Both implementations are
bottlenecked on the same kind of CPU work (regex matching, dict lookup,
string compare, hash-keyed equality). When the candidate count grows
10x, both services slow down ~10x. There's no qualitative regime change.
The constant factor is what differs, and that constant factor is the
language/runtime overhead per primitive operation.

### Where Python is "good enough"

For workload A, Python serves ~2,700 req/s at p99 31 ms. That is fine for
a service behind a load balancer that handles maybe a few hundred req/s
per replica, with single-digit-millisecond user-visible latency once you
account for network. If the upstream system bursts to thousands of req/s
the gap matters; if it doesn't, Python with FastAPI + sync handlers is
boring and shippable.

### Honest caveats

- This algorithm runs **entirely** in user code on both sides. It's not
  a thin Python wrapper around a C extension. So this is a real
  language/runtime comparison, not a "Python is great because numpy" one.
- The benchmark sends an identical request body N times per workload.
  Realistic traffic would vary the body, which would slightly hurt
  cache locality for both services but more for the JIT-less Python
  interpreter (regex compilation is cached, dict lookups still hit the
  same buckets). Probably widens the Rust lead by a few percent.
- The Python service runs sync handlers in FastAPI's threadpool, so it
  uses multiple cores. The GIL still serializes the matcher's Python
  bytecode, but I/O and `re` module calls release it briefly. An
  `async def` handler with inline scoring would block the event loop
  and serialize everything; that would make Python look much worse and
  isn't representative of how you'd write the service.
- The Rust service does scoring inline in the axum handler, no
  `spawn_blocking`. At workload C (1,000 candidates) a single match
  call takes ~30 ms inline, which would stall an axum worker for that
  long under extreme load. `spawn_blocking` would help the worst case
  at the cost of overhead per request; the benchmark suggests inline
  is fine for these sizes.

### What changes with...

- **Batching:** both wins shrink, because Python amortizes per-request
  overhead better. Rust still wins on raw CPU but the gap narrows.
- **Larger candidate fan-out (10k+ candidates):** the gap probably
  holds or widens slightly. Python's per-iteration regex/dict cost
  compounds linearly.
- **Structured input that skips parsing:** about half of the work in
  each request is regex-based parsing. Cutting that out roughly halves
  the work, and the language gap should remain proportional.
- **Multiple Python workers:** running Python with N uvicorn workers
  trades latency overhead (each request lands on one worker, no GIL
  contention) for memory cost (each worker is a full Python process).
  Could realistically close half of the throughput gap at the cost of
  ~4x memory.

### When to pick each in production

- **Pick Python** when the algorithm is well-tested in Python already,
  the team's expertise is there, request volume is modest, and the
  service is one of many behind a load balancer. The 15x gap costs
  hardware, not user-perceived latency.
- **Pick Rust** when (a) tail latency under load is part of the SLA,
  (b) a single replica needs to handle thousands of req/s, or (c)
  memory is constrained. Rust's image is also ~50% smaller (158 MB vs
  293 MB for the multi-stage Docker images here), which compounds
  across replicas.

## Image sizes

Built via `docker compose build`; pinned to `python:3.11-slim-bookworm`
and `debian:bookworm-slim` runtime images (rust binary copied in from
a `rust:1.82-slim-bookworm` builder stage).

| Image | Size |
|---|---:|
| `address-matcher-rust:latest` | 158 MB |
| `address-matcher-python:latest` | 293 MB |

Both are above the SPEC §9a targets (100 MB Rust, 200 MB Python).
Reaching those targets would require Alpine, musl, or distroless
tricks that the spec explicitly calls out as not worth the clarity
cost. The python image carries the full standard library plus
fastapi/uvicorn/pydantic and their transitive deps; the rust image
carries `debian:bookworm-slim` (~80 MB) plus `curl` for the
healthcheck plus the ~10 MB release binary.
