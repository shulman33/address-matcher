#!/usr/bin/env bash
# Run the benchmark harness against running python (:8001) and rust (:8002)
# services. Start them with `docker compose up` or `bazel run //services/...:server`
# before invoking this script.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RESULTS_DIR="${REPO_ROOT}/bench/results"
FIXTURE="${REPO_ROOT}/fixtures/benchmark.json"
PY_URL="${PY_URL:-http://127.0.0.1:8001}"
RS_URL="${RS_URL:-http://127.0.0.1:8002}"
CONCURRENCY="${CONCURRENCY:-50}"
WARMUP="${WARMUP:-500}"
RUNS="${RUNS:-3}"

# workload : total requests
WORKLOADS=(
  "A:10000"
  "B:1000"
  "C:100"
)

require() {
  command -v "$1" >/dev/null 2>&1 || { echo "missing $1; install with: brew install $1"; exit 1; }
}
require oha
require jq
require curl

if [[ ! -f "${FIXTURE}" ]]; then
  echo "missing ${FIXTURE}; regenerate with: bazel run //tools:generate_fixtures -- --output \$(pwd)/fixtures/benchmark.json"
  exit 1
fi

for url in "${PY_URL}/health" "${RS_URL}/health"; do
  if ! curl -sf "$url" >/dev/null; then
    echo "service at $url not responding; start with 'docker compose up' or 'bazel run //services/<lang>:server'"
    exit 1
  fi
done

mkdir -p "${RESULTS_DIR}"

# Extract per-workload payloads (oha sends the same body N times).
for w in A B C; do
  jq -c ".${w}" "${FIXTURE}" > "${RESULTS_DIR}/payload_${w}.json"
done

run_oha() {
  local n="$1" url="$2" payload="$3" out="$4"
  oha -n "${n}" -c "${CONCURRENCY}" -m POST \
    -D "${payload}" -H "Content-Type: application/json" \
    --no-tui --output-format json "${url}/match" > "${out}"
}

echo "warming up ${WARMUP} requests per service..."
for url in "${PY_URL}" "${RS_URL}"; do
  oha -n "${WARMUP}" -c 10 -m POST \
    -D "${RESULTS_DIR}/payload_A.json" -H "Content-Type: application/json" \
    --no-tui --output-format json "${url}/match" > /dev/null
done

for entry in "${WORKLOADS[@]}"; do
  workload="${entry%%:*}"
  requests="${entry##*:}"
  for service in python rust; do
    if [[ "$service" == "python" ]]; then url="${PY_URL}"; else url="${RS_URL}"; fi
    for ((run=1; run<=RUNS; run++)); do
      out="${RESULTS_DIR}/${service}_${workload}_run${run}.json"
      echo "  ${service} ${workload} run${run} (n=${requests}, c=${CONCURRENCY})"
      run_oha "${requests}" "${url}" "${RESULTS_DIR}/payload_${workload}.json" "${out}"
    done
  done
done

echo "done. analyze with: bazel run //bench:analyze"
