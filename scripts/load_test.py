"""Start real service replicas and measure how throughput changes with their number.

    py scripts/load_test.py

Each replica is limited to a few CPU threads, as a small container would be.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from melodai.services.remote import RemoteRetriever  # noqa: E402

FIRST_PORT = 8101
THREADS_PER_REPLICA = 2


def start(port: int) -> subprocess.Popen:
    env = {
        **os.environ,
        "MELODAI_TORCH_THREADS": str(THREADS_PER_REPLICA),
        "OMP_NUM_THREADS": str(THREADS_PER_REPLICA),
        "HF_HUB_OFFLINE": "1",
    }
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "melodai.services.retrieval_api:create_app",
         "--factory", "--app-dir", str(ROOT / "src"), "--port", str(port),
         "--log-level", "warning"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def wait_until_ready(url: str, process: subprocess.Popen, timeout: float = 180) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"service at {url} exited early")
        try:
            httpx.get(f"{url}/health", timeout=2).raise_for_status()
            return
        except httpx.HTTPError:
            time.sleep(0.5)
    raise RuntimeError(f"service at {url} did not start")


def run_load(retriever: RemoteRetriever, requests: int, concurrency: int):
    queries = [c["query"] for c in json.loads(
        (ROOT / "data" / "eval_queries.json").read_text(encoding="utf-8"))["free_text"]]

    def one(i):
        began = time.perf_counter()
        try:
            retriever.retrieve(f"{queries[i % len(queries)]} {began}", 50, range(1, 51))
        except Exception:
            return None
        return time.perf_counter() - began

    began = time.perf_counter()
    with ThreadPoolExecutor(concurrency) as pool:
        times = list(pool.map(one, range(requests)))
    elapsed = time.perf_counter() - began
    good = sorted(t for t in times if t is not None)
    p95 = good[int(len(good) * 0.95) - 1] if good else float("nan")
    return len(good) / elapsed, p95, requests - len(good)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=400)
    parser.add_argument("--concurrency", type=int, default=16)
    args = parser.parse_args()

    ports = [FIRST_PORT + i for i in range(4)]
    urls = [f"http://127.0.0.1:{p}" for p in ports]
    processes = [start(p) for p in ports]
    try:
        for url, process in zip(urls, processes):
            wait_until_ready(url, process)
        print(f"{os.cpu_count()} CPUs, {THREADS_PER_REPLICA} threads per replica, "
              f"{args.requests} requests, concurrency {args.concurrency}\n")
        print(f"{'replicas':>8}{'requests/s':>12}{'p95 ms':>9}{'failed':>8}")
        for count in (1, 2, 4):
            retriever = RemoteRetriever(urls[:count], timeout=120)
            run_load(retriever, 20 * count, count)  # warm up
            rate, p95, failed = run_load(retriever, args.requests, args.concurrency)
            print(f"{count:>8}{rate:>12.1f}{p95 * 1000:>9.0f}{failed:>8}")

        processes[0].kill()
        processes[0].wait()
        _, _, failed = run_load(RemoteRetriever(urls, timeout=120), 100, args.concurrency)
        print(f"\nOne of 4 replicas killed: {failed} of 100 requests failed")
    finally:
        for process in processes:
            process.kill()


if __name__ == "__main__":
    main()
