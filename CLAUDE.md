# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project purpose

Portfolio piece targeting the MongoDB Developer Productivity / Build Team role (see `job-posting.md`). The repo exists to put **Rust** and **Bazel** on the user's resume, with a secondary goal of producing a defensible benchmark writeup that shows engineering judgment about Python-vs-Rust tradeoffs.

The artifact is two HTTP services (Python + Rust) that implement an **identical** field-weighted address-matching algorithm, built with Bazel (bzlmod), and benchmarked head-to-head. The matching algorithm intentionally mirrors a real production system the user worked on.

`SPEC.md` is the source of truth. Read it before doing anything substantive; it specifies the API contract, parser steps, scoring weights, band thresholds, repo layout, Bazel targets, benchmark methodology, and implementation order. Do not deviate from SPEC.md without flagging it.

## Current state

The repo is **pre-implementation**. Only `SPEC.md`, `job-posting.md`, and the user's resume PDF exist. Not a git repo yet. The first task is the Bazel skeleton (SPEC §11 step 1).

## Hard constraints (from SPEC)

- **Both parsers must be bit-identical.** The correctness suite asserts exact score equality (integer point pool, no float drift) between Python and Rust. When parsers diverge, fix the parser, never loosen the test.
- **Bazel with `bzlmod` / `MODULE.bazel`.** No legacy `WORKSPACE`. Old tutorials will mislead.
- **No fuzzy-match libraries.** Matching is exact equality on normalized fields. This is a deliberate engineering choice (mirrors prod, makes the two implementations comparable, keeps deps small); call it out in the writeup.
- **Release builds for benchmarks.** `bazel build -c opt` for Rust. Debug-mode Rust is slower than Python and would invalidate the comparison.
- **Warm up before measuring.** First 500 requests are discarded; they include JIT/allocator/connection warmup.
- **Follow SPEC §11 phasing.** Each step produces a shippable artifact; if time runs out, stop and document the rest as future work.

## Commands

Two build paths exist deliberately. **Docker is the path for anyone running the project** (the user does not have Rust installed locally and reviewers shouldn't need to either). **Bazel is the path for development and the cross-language correctness suite.**

Docker (default for running, see SPEC §9a):

- `docker compose up` brings up Python on `:8001` and Rust on `:8002`
- `docker compose up --build` after code changes

Bazel (development, tests, benchmarks, per SPEC §5):

- `bazel build //services/python:server` / `bazel build //services/rust:server`
- `bazel run //services/python:server` (port 8001) / `bazel run //services/rust:server` (port 8002)
- `bazel test //...` runs Python unit tests, Rust unit tests, and the cross-language correctness suite
- `bazel run //bench:compare` runs the full benchmark harness
- `bazel build -c opt //...` for release builds (required before any benchmark run)

## Docker conventions (see SPEC §9a)

- Multi-stage Dockerfiles per service, native tooling inside (cargo for Rust, pip/uv for Python). **Do not invoke Bazel from inside the container**; it bloats the image and the runtime image only needs the built artifact.
- Pinned base image tags, never `latest`. Rust runtime aims under ~100 MB, Python under ~200 MB. Smallest realistic, not smallest possible: skip Alpine/musl/distroless tricks that cost clarity.
- Dockerfiles must be readable in 30 seconds. No clever `RUN` chains beyond what layer caching requires. Comment only when a step would surprise a reader.
- `.dockerignore` excludes `target/`, `__pycache__/`, `.venv/`, `bazel-*`, `.git/`.

## Out of scope

Explicitly **do not** add: container builds (`rules_oci`), custom Bazel rules, remote caching, TLS/auth, gRPC, real address datasets (USPS / OpenAddresses), P.O. Box parsing, international address formats, frontend/dashboard. See SPEC §9.

## Risk notes

`rules_rust` + Bazel setup can eat hours. If `rules_rust` exceeds ~90 minutes of yak-shaving, the SPEC's fallback is: use plain `cargo` for Rust, document Bazel integration as in-progress, and ship the rest. The Python side and the perf writeup still stand on their own.

## Coding principles (apply everywhere)

**Think in types first.** Before writing any function, sketch the input and output types and the data structures that flow between them. When the types are right the code falls out. In Rust this means leaning on the type system (`Option`, `Result`, enums, newtypes). In Python **use Pydantic models** for all structured data: HTTP request/response shapes, the parsed `Address`, scoring results, fixture rows. Prefer Pydantic over `dataclass`, `TypedDict`, or plain dicts; the runtime validation catches parser bugs at the boundary and the model is self-documenting. Use `Enum` for closed value sets (e.g. the `HIGH`/`MEDIUM`/`LOW` band). Make illegal states unrepresentable rather than guarded against at runtime.

**Parse, don't validate.** Convert raw input (HTTP body, regex captures) into a structured type once at the boundary, then pass the structured type around. Downstream code should not re-check shape it has already been promised.

**Modular, not fragmented.** Split when a unit has one job and a clear interface. Do not split for the sake of splitting. A 40-line function that reads top-to-bottom is better than five 8-line functions that force the reader to jump around.

**DRY, but only after the third repetition.** Two similar blocks are a coincidence; three is a pattern. Premature abstraction is worse than duplication because it locks in the wrong shape. The matcher logic in particular must be byte-for-byte identical between Python and Rust, which is intentional duplication and not a DRY violation.

**Comments explain why, not what.** Well-named functions and variables already say what the code does. Only comment when a reader would otherwise be confused: a non-obvious invariant, a workaround, a deliberate deviation from the obvious approach. Never comment out code; delete it (git remembers).

**No emojis. No em dashes.** In code, comments, commit messages, docs, or any generated prose. Use commas, semicolons, parentheses, or new sentences instead.

**Try/except is for specific, expected failure modes.** Wrap only the smallest expression that can actually throw the exception you are handling, catch the specific exception class, and either recover meaningfully or re-raise with added context. Never `except Exception: pass`, never bare `except:`. In Rust this maps to: prefer `Result<T, E>` propagation with `?`, reserve `panic!` for genuine invariants, and never `.unwrap()` on untrusted input.

**Fail fast at boundaries.** Validate at the HTTP layer or the parser entry point; trust the data once it is inside the system. Do not sprinkle defensive checks throughout internal code for conditions that cannot occur given the types.

**Pure functions where you can.** The parser, normalizer, and scorer are pure: same input, same output, no I/O, no global state. Keep them that way. It makes them trivially testable and a precondition for the bit-identical Python/Rust requirement.

**Name things so the code reads as prose.** `score_candidate(query, candidate)` not `process(a, b)`. `is_high_band(score)` not `check(s)`. If you need a comment to explain a name, rename it.

**No premature optimization, but this project's whole point is the benchmark.** Write the clear version first. If a profile shows a hot spot, optimize it and document the tradeoff in `BENCHMARKS.md`. Speculative micro-optimizations that obscure the algorithm are a net loss.

**Tests assert behavior, not implementation.** A test should still pass if the implementation is rewritten as long as the contract holds. The correctness suite is exactly this: it does not care how the parser is structured, only that scores agree.
