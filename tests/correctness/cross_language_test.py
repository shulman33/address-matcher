"""Cross-language correctness test.

Boots both the python (fastapi) and rust (axum) services on ephemeral
ports, replays fixtures/correctness.json through both, and asserts the
JSON responses agree on best_match, best_band, best_score, and per-
candidate field_matches.
"""

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from python.runfiles import Runfiles


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("", 0))
        return int(s.getsockname()[1])


def _wait_for_health(url: str, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            r = httpx.get(url, timeout=1.0)
            if r.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise RuntimeError(f"service at {url} did not become healthy within {timeout}s")


@pytest.fixture(scope="module")
def runfiles_helper() -> Runfiles:
    r = Runfiles.Create()
    if r is None:
        raise RuntimeError("Runfiles.Create returned None")
    return r


@pytest.fixture(scope="module")
def fixtures(runfiles_helper: Runfiles) -> list[dict]:
    path = runfiles_helper.Rlocation("_main/fixtures/correctness.json")
    if path is None:
        raise RuntimeError("could not locate fixtures/correctness.json in runfiles")
    return json.loads(Path(path).read_text())


@pytest.fixture(scope="module")
def services(runfiles_helper: Runfiles) -> Iterator[dict[str, str]]:
    python_bin = runfiles_helper.Rlocation("_main/services/python/server")
    rust_bin = runfiles_helper.Rlocation("_main/services/rust/server")
    if python_bin is None or rust_bin is None:
        raise RuntimeError("could not locate server binaries in runfiles")

    py_port = _free_port()
    rs_port = _free_port()

    py_env = {**os.environ, "PORT": str(py_port)}
    rs_env = {**os.environ, "PORT": str(rs_port)}

    py_proc = subprocess.Popen(
        [python_bin],
        env=py_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    rs_proc = subprocess.Popen(
        [rust_bin],
        env=rs_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    try:
        _wait_for_health(f"http://localhost:{py_port}/health")
        _wait_for_health(f"http://localhost:{rs_port}/health")
        yield {
            "python": f"http://localhost:{py_port}",
            "rust": f"http://localhost:{rs_port}",
        }
    finally:
        for p in (py_proc, rs_proc):
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


def _post_match(base_url: str, query: str, candidates: list[str]) -> dict:
    r = httpx.post(
        f"{base_url}/match",
        json={"query": query, "candidates": candidates},
        timeout=10.0,
    )
    r.raise_for_status()
    return r.json()


def test_services_agree(services: dict[str, str], fixtures: list[dict]) -> None:
    failures: list[str] = []
    for fx in fixtures:
        py_resp = _post_match(services["python"], fx["query"], fx["candidates"])
        rs_resp = _post_match(services["rust"], fx["query"], fx["candidates"])
        if py_resp != rs_resp:
            failures.append(f"{fx['name']}:\n  python={py_resp!r}\n  rust=  {rs_resp!r}")
    assert not failures, "\n\n".join(failures)


def test_python_matches_spec_expectations(services: dict[str, str], fixtures: list[dict]) -> None:
    failures: list[str] = []
    for fx in fixtures:
        resp = _post_match(services["python"], fx["query"], fx["candidates"])
        if resp["best_match"] != fx["expected_best"]:
            failures.append(
                f"{fx['name']}: best_match {resp['best_match']!r} != expected {fx['expected_best']!r}"
            )
        if resp["best_score"] != fx["expected_score"]:
            failures.append(
                f"{fx['name']}: best_score {resp['best_score']} != expected {fx['expected_score']}"
            )
        if resp["best_band"] != fx["expected_band"]:
            failures.append(
                f"{fx['name']}: best_band {resp['best_band']} != expected {fx['expected_band']}"
            )
    assert not failures, "\n".join(failures)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
