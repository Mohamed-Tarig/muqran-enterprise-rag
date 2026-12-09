"""Load test of the query API on one GPU.

Closed loop: N virtual users, each a separate directory identity, ask one
question after another with no think time (worst case for the GPU). Reports
throughput, latency percentiles, rejections, the server's own per-stage
times (from /metrics) and peak GPU memory.

    uv run python -m scripts.dev_identity seed-load-users --count 20
    RATE_LIMIT_PER_MINUTE=1000 uv run uvicorn app.main:app --port 8077 &
    uv run python -m eval.load.run_load --base-url http://127.0.0.1:8077 \\
        --levels 1 2 4 8 --duration 90 --label gate2

``--burst N`` instead sends N requests at the same instant, to check that the
waiting line rejects the excess immediately rather than queueing it.
"""

import argparse
import asyncio
import json
import random
import re
import statistics
import time
from datetime import UTC, datetime

import httpx

from eval.run_retrieval import RESULTS, load_dataset
from scripts.dev_identity import DOMAIN, issue_token, load_test_users

STAGE = re.compile(
    r'^muqran_stage_seconds_(sum|count)\{stage="(\w+)"\} ([0-9.e+-]+)$', re.MULTILINE
)


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(p / 100 * len(ordered)))], 1)


def stage_totals(client: httpx.Client) -> dict[str, tuple[float, float]]:
    text = client.get("/metrics").text
    totals: dict[str, list[float]] = {}
    for kind, stage, value in STAGE.findall(text):
        totals.setdefault(stage, [0.0, 0.0])[kind == "count"] = float(value)
    return {k: (v[0], v[1]) for k, v in totals.items()}


def stage_means(before: dict, after: dict) -> dict[str, float | None]:
    means = {}
    for stage, (total, count) in after.items():
        t0, c0 = before.get(stage, (0.0, 0.0))
        n = count - c0
        means[stage] = round((total - t0) / n * 1000, 1) if n else None
    return means


class GpuSampler:
    """Peak GPU memory and mean utilisation while a level runs."""

    def __init__(self):
        self.samples: list[tuple[int, int]] = []
        self._task = None

    async def _run(self):
        while True:
            try:
                proc = await asyncio.create_subprocess_exec(
                    "nvidia-smi",
                    "--query-gpu=memory.used,utilization.gpu",
                    "--format=csv,noheader,nounits",
                    stdout=asyncio.subprocess.PIPE,
                )
                out, _ = await proc.communicate()
                mem, util = (int(x) for x in out.decode().strip().split(","))
                self.samples.append((mem, util))
            except (OSError, ValueError):
                pass
            await asyncio.sleep(1)

    def __enter__(self):
        self._task = asyncio.get_running_loop().create_task(self._run())
        return self

    def __exit__(self, *exc):
        self._task.cancel()

    def summary(self) -> dict:
        if not self.samples:
            return {}
        return {
            "gpu_memory_peak_mib": max(m for m, _ in self.samples),
            "gpu_util_mean_pct": round(statistics.mean(u for _, u in self.samples)),
        }


async def virtual_user(client, token, questions, deadline, results, backoff=True):
    """``backoff``: honour Retry-After on 429/503, as a well-behaved client
    does. Without it, rejected users retry at once (a retry storm)."""
    headers = {"Authorization": f"Bearer {token}"}
    while time.monotonic() < deadline:
        question = random.choice(questions)
        started = time.perf_counter()
        try:
            response = await client.post(
                "/v1/ask", json={"question": question}, headers=headers
            )
            code = response.status_code
            status = response.json().get("status") if code == 200 else None
            retry_after = float(response.headers.get("Retry-After", 0))
        except httpx.HTTPError:
            code, status, retry_after = 0, None, 1.0
        results.append(
            {
                "code": code,
                "status": status,
                "ms": (time.perf_counter() - started) * 1000,
            }
        )
        if backoff and code in (0, 429, 503):
            remaining = max(0.0, deadline - time.monotonic())
            await asyncio.sleep(min(retry_after, remaining))


def summarize(results: list[dict], seconds: float) -> dict:
    ok = [r["ms"] for r in results if r["code"] == 200]
    codes: dict[str, int] = {}
    for r in results:
        codes[str(r["code"])] = codes.get(str(r["code"]), 0) + 1
    return {
        "requests": len(results),
        "answers_per_minute": round(len(ok) / seconds * 60, 1),
        "latency_ms_p50": percentile(ok, 50),
        "latency_ms_p95": percentile(ok, 95),
        "latency_ms_p99": percentile(ok, 99),
        "status_codes": codes,
        "rejected_rate": round(1 - len(ok) / len(results), 3) if results else None,
    }


async def run_level(base_url, tokens, questions, users, duration, backoff) -> dict:
    results: list[dict] = []
    with httpx.Client(base_url=base_url, timeout=10) as sync:
        before = stage_totals(sync)
    async with httpx.AsyncClient(base_url=base_url, timeout=120) as client:
        with GpuSampler() as gpu:
            deadline = time.monotonic() + duration
            started = time.monotonic()
            await asyncio.gather(
                *(
                    virtual_user(
                        client, tokens[i], questions, deadline, results, backoff
                    )
                    for i in range(users)
                )
            )
            elapsed = time.monotonic() - started
    with httpx.Client(base_url=base_url, timeout=10) as sync:
        after = stage_totals(sync)
    return {
        "concurrent_users": users,
        "client_backoff": backoff,
        **summarize(results, elapsed),
        "server_stage_ms_mean": stage_means(before, after),
        **gpu.summary(),
    }


async def run_burst(base_url, tokens, questions, size) -> dict:
    results: list[dict] = []
    async with httpx.AsyncClient(base_url=base_url, timeout=120) as client:

        async def one(i):
            started = time.perf_counter()
            response = await client.post(
                "/v1/ask",
                json={"question": random.choice(questions)},
                headers={"Authorization": f"Bearer {tokens[i % len(tokens)]}"},
            )
            results.append(
                {
                    "code": response.status_code,
                    "status": None,
                    "ms": (time.perf_counter() - started) * 1000,
                }
            )

        started = time.monotonic()
        await asyncio.gather(*(one(i) for i in range(size)))
        elapsed = time.monotonic() - started
    rejected = [r["ms"] for r in results if r["code"] == 503]
    return {
        "burst": size,
        **summarize(results, elapsed),
        "rejection_ms_max": round(max(rejected), 1) if rejected else None,
        "wall_seconds": round(elapsed, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8077")
    parser.add_argument("--levels", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument("--duration", type=float, default=90.0)
    parser.add_argument("--burst", type=int)
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument("--label", required=True)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--no-backoff",
        action="store_true",
        help="Retry rejected requests at once (retry-storm scenario)",
    )
    args = parser.parse_args()

    random.seed(args.seed)
    questions = [r["question"] for r in load_dataset()]
    tokens = [
        issue_token(f"{name}@{DOMAIN}", 120) for name, *_ in load_test_users(args.users)
    ]

    if args.burst:
        report = {
            "burst": asyncio.run(
                run_burst(args.base_url, tokens, questions, args.burst)
            )
        }
        print(json.dumps(report, indent=2))
    else:
        levels = []
        for users in args.levels:
            level = asyncio.run(
                run_level(
                    args.base_url,
                    tokens,
                    questions,
                    users,
                    args.duration,
                    not args.no_backoff,
                )
            )
            levels.append(level)
            print(json.dumps(level, ensure_ascii=False))
        report = {"levels": levels}

    report |= {
        "label": args.label,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    out = RESULTS / f"load_{args.label}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
