"""Scale one Docker service at a time and measure whole requests.

    docker compose build
    python scripts/load_test_docker.py

The other services are held at four replicas. No AI explanations are requested
and no Groq key is passed to the containers.
"""
import argparse
import json
import os
import re
import subprocess
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
URL = f"http://127.0.0.1:{os.environ.get('MELODAI_PORT', '8501')}"
TIERS = ("retrieval", "ranking", "web")
ENV = {**os.environ, "GROQ_API_KEY": ""}


def compose(*args: str) -> str:
    done = subprocess.run(["docker", "compose", *args], cwd=ROOT, env=ENV,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise RuntimeError(done.stderr[-2000:])
    return done.stdout


def scale(counts: dict) -> None:
    flags = [f for name, n in counts.items() for f in ("--scale", f"{name}={n}")]
    command = ("up", "--detach", "--no-build", "--wait", *flags)
    try:
        compose(*command)
    except RuntimeError:  # Docker Desktop occasionally fails an API call
        time.sleep(10)
        compose(*command)
    time.sleep(5)  # let the gateway look the replicas up again


def drive(queries, requests: int, concurrency: int, search: bool):
    """One load generator process. Returns (start, end, latencies; None = failed)."""
    limits = httpx.Limits(max_connections=concurrency)
    with httpx.Client(base_url=URL, timeout=60, limits=limits, trust_env=False) as client:
        def one(i):
            began = time.perf_counter()
            # An empty profile is still ranked but needs no semantic search.
            profile = {"vibe": f"{queries[i % len(queries)]} {began}"} if search else {}
            try:
                response = client.post("/recommend", json={"profile": profile, "explain": False})
                response.raise_for_status()
                if response.json()["warning"]:
                    return None  # answered without retrieval
            except httpx.HTTPError:
                return None
            return time.perf_counter() - began

        started = time.time()
        with ThreadPoolExecutor(concurrency) as pool:
            times = list(pool.map(one, range(requests)))
        return started, time.time(), times


def run_load(generators, queries, requests: int, concurrency: int, search: bool):
    """Split the load over processes: one Python process tops out near 100 requests/s."""
    n = generators._max_workers
    parts = list(generators.map(drive, [queries] * n, [requests // n] * n,
                                [max(1, concurrency // n)] * n, [search] * n))
    elapsed = max(end for _, end, _ in parts) - min(start for start, _, _ in parts)
    times = [t for _, _, part in parts for t in part]
    good = sorted(t for t in times if t is not None)
    p95 = good[int(len(good) * 0.95) - 1] if good else float("nan")
    return len(good) / elapsed, p95, len(times) - len(good)


def requests_per_replica(service: str, since: str) -> list:
    path = {"retrieval": "/retrieve", "ranking": "/recommend", "web": "/recommend"}[service]
    log = compose("logs", "--since", since, service)
    names = Counter(line.split("|")[0].strip() for line in log.splitlines()
                    if re.search(f"POST {path}", line))
    return sorted(names.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=2400)
    parser.add_argument("--concurrency", type=int, default=64)
    parser.add_argument("--generators", type=int, default=8, help="load processes")
    parser.add_argument("--tiers", nargs="+", choices=TIERS, default=list(TIERS))
    parser.add_argument("--without-search", action="store_true",
                        help="skip retrieval, to find the limits of ranking and web")
    args = parser.parse_args()
    search = not args.without_search
    queries = [c["query"] for c in json.loads(
        (ROOT / "data" / "eval_queries.json").read_text(encoding="utf-8"))["free_text"]]

    print(f"{args.requests} requests, concurrency {args.concurrency}, search {'on' if search else 'off'}")
    generators = ProcessPoolExecutor(args.generators)
    for tier in args.tiers:
        print(f"\nscaling {tier} (others: 4 replicas)")
        print(f"{'replicas':>8}{'requests/s':>12}{'p95 ms':>9}{'failed':>8}  per replica")
        for count in (1, 2, 4):
            scale({name: (count if name == tier else 4) for name in TIERS})
            run_load(generators, queries, 200, args.concurrency, search)  # warm up
            since = f"{int(time.time())}"
            rate, p95, failed = run_load(
                generators, queries, args.requests, args.concurrency, search)
            time.sleep(1)
            print(f"{count:>8}{rate:>12.1f}{p95 * 1000:>9.0f}{failed:>8}  "
                  f"{requests_per_replica(tier, since)}", flush=True)


if __name__ == "__main__":
    main()
