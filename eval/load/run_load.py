"""Load test of the query API on one GPU.

Closed loop: N virtual users, each a separate directory identity, ask one
question after another with no think time (worst case for the GPU). Reports
HTTP and application outcomes, latency percentiles, rejections with their
reasons, the server's own per-stage times (from /metrics, including time in
line for a generation slot) and GPU memory.

    uv run python -m scripts.dev_identity seed-load-users --count 20
    RATE_LIMIT_PER_MINUTE=1000 uv run uvicorn app.main:app --port 8077 &
    uv run python -m eval.load.run_load --base-url http://127.0.0.1:8077 \\
        --levels 1 2 4 8 --duration 90 --label gate2 --server-note "gate=2"

``--burst N`` sends N requests at the same instant instead, to check that
the waiting line rejects the excess immediately rather than queueing it.
``--storm-users N`` adds N users that ignore Retry-After next to the
well-behaved ones, reported as a separate cohort. ``--no-backoff`` makes
every user ignore it.

The server's settings (rate limit, gate size) are not visible from outside;
pass them in ``--server-note`` so the result file says what produced it.
"""

import argparse
import asyncio
import json
import math
import random
import re
import statistics
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from eval.run_retrieval import RESULTS, load_dataset
from scripts.dev_identity import DOMAIN, issue_token, load_test_users

STAGE = re.compile(
    r'^muqran_stage_seconds_(sum|count)\{stage="(\w+)"\} ([0-9.e+-]+)$', re.MULTILINE
)
BUCKET = re.compile(
    r'^muqran_stage_seconds_bucket\{le="([^"]+)",stage="(\w+)"\} ([0-9.e+-]+)$',
    re.MULTILINE,
)
MAX_RETRY_AFTER = 60.0


def percentile(values: list[float], p: float) -> float | None:
    """Nearest rank: the smallest value with at least p% of values at or below."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return round(ordered[rank - 1], 1)


def retry_after_seconds(value: str | None) -> float | None:
    """Retry-After as delay-seconds or an HTTP date, bounded; None if absent
    or unreadable."""
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()
        except (TypeError, ValueError, IndexError):
            return None
    return min(max(seconds, 0.0), MAX_RETRY_AFTER)


def rejection_reason(code: int, body: object) -> str | None:
    if code == 429:
        return "rate_limit"
    if code == 503:
        detail = body.get("detail", "") if isinstance(body, dict) else ""
        return "capacity" if "busy" in str(detail) else "unavailable"
    return None


async def ask_once(client: httpx.AsyncClient, token: str, question: str) -> dict:
    """One request, never raising: transport failures and malformed bodies
    are outcomes to count, not reasons to lose the run."""
    started = time.perf_counter()
    try:
        response = await client.post(
            "/v1/ask",
            json={"question": question},
            headers={"Authorization": f"Bearer {token}"},
        )
    except httpx.HTTPError as exc:
        return {
            "code": 0,
            "status": None,
            "reason": f"transport:{type(exc).__name__}",
            "retry_after": None,
            "ms": (time.perf_counter() - started) * 1000,
        }
    ms = (time.perf_counter() - started) * 1000
    try:
        body = response.json()
    except ValueError:
        body = None
    status = None
    if response.status_code == 200:
        status = body.get("status") if isinstance(body, dict) else "malformed"
    return {
        "code": response.status_code,
        "status": status,
        "reason": rejection_reason(response.status_code, body),
        "retry_after": retry_after_seconds(response.headers.get("Retry-After")),
        "ms": ms,
    }


def scrape(client: httpx.Client) -> tuple[dict, dict]:
    """(sum, count) and cumulative bucket counts per stage. Raises on a
    failed scrape rather than silently reporting zeros."""
    response = client.get("/metrics")
    response.raise_for_status()
    totals: dict[str, list[float]] = {}
    for kind, stage, value in STAGE.findall(response.text):
        totals.setdefault(stage, [0.0, 0.0])[kind == "count"] = float(value)
    buckets: dict[str, dict[float, float]] = {}
    for le, stage, value in BUCKET.findall(response.text):
        buckets.setdefault(stage, {})[float(le)] = float(value)
    return {k: (v[0], v[1]) for k, v in totals.items()}, buckets


def stage_report(before: tuple[dict, dict], after: tuple[dict, dict]) -> dict:
    """Per stage over the run: observations, mean, and a p95 upper bound from
    histogram bucket deltas. Two scrapes must come from the same process
    (one replica); a falling counter means a restart and voids the stage."""
    (t0, b0), (t1, b1) = before, after
    report = {}
    for stage, (total, count) in t1.items():
        s0, c0 = t0.get(stage, (0.0, 0.0))
        n = count - c0
        if n < 0:
            report[stage] = {"error": "counter_reset"}
            continue
        entry: dict = {"count": int(n), "mean_ms": None, "p95_ms_at_most": None}
        if n:
            entry["mean_ms"] = round((total - s0) / n * 1000, 1)
            target = 0.95 * n
            for le in sorted(b1.get(stage, {})):
                if b1[stage][le] - b0.get(stage, {}).get(le, 0.0) >= target:
                    entry["p95_ms_at_most"] = (
                        None if math.isinf(le) else round(le * 1000)
                    )
                    break
        report[stage] = entry
    return report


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
    while time.monotonic() < deadline:
        result = await ask_once(client, token, random.choice(questions))
        results.append(result)
        if backoff and result["code"] in (0, 429, 503):
            wait = result["retry_after"] if result["retry_after"] is not None else 1.0
            remaining = max(0.0, deadline - time.monotonic())
            await asyncio.sleep(min(wait, remaining))


def summarize(results: list[dict], seconds: float) -> dict:
    """``http_200_per_minute`` counts every 200, which includes abstentions
    and conflicts; ``statuses`` gives the mix. Latency is over 200s only."""
    ok = [r for r in results if r["code"] == 200]
    latencies = [r["ms"] for r in ok]
    codes: dict[str, int] = {}
    statuses: dict[str, int] = {}
    reasons: dict[str, int] = {}
    for r in results:
        codes[str(r["code"])] = codes.get(str(r["code"]), 0) + 1
        if r["status"]:
            statuses[r["status"]] = statuses.get(r["status"], 0) + 1
        if r["reason"]:
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    rejected = [r for r in results if r["code"] in (429, 503)]
    return {
        "requests": len(results),
        "http_200_per_minute": round(len(ok) / seconds * 60, 1),
        "answered_per_minute": round(statuses.get("answered", 0) / seconds * 60, 1),
        "latency_ms_p50": percentile(latencies, 50),
        "latency_ms_p95": percentile(latencies, 95),
        "latency_ms_p99": percentile(latencies, 99),
        "status_codes": codes,
        "statuses": statuses,
        "rejection_reasons": reasons,
        "rejections_with_retry_after": sum(
            r["retry_after"] is not None for r in rejected
        ),
        "rejected_rate": round(1 - len(ok) / len(results), 3) if results else None,
        "latencies_ms": sorted(round(x) for x in latencies),
    }


async def run_level(
    base_url, tokens, questions, users, duration, backoff, storm_users=0
) -> dict:
    """``users`` well-behaved (or not, per ``backoff``) plus ``storm_users``
    that never back off, each cohort summarized on its own."""
    cohorts: dict[str, list[dict]] = {"main": [], "storm": []}
    with httpx.Client(base_url=base_url, timeout=10) as sync:
        before = scrape(sync)
    async with httpx.AsyncClient(base_url=base_url, timeout=120) as client:
        with GpuSampler() as gpu:
            started = time.monotonic()
            deadline = started + duration
            await asyncio.gather(
                *(
                    virtual_user(
                        client, tokens[i], questions, deadline, cohorts["main"], backoff
                    )
                    for i in range(users)
                ),
                *(
                    virtual_user(
                        client,
                        tokens[users + i],
                        questions,
                        deadline,
                        cohorts["storm"],
                        False,
                    )
                    for i in range(storm_users)
                ),
            )
            elapsed = time.monotonic() - started
    with httpx.Client(base_url=base_url, timeout=10) as sync:
        after = scrape(sync)
    level = {
        "concurrent_users": users,
        "client_backoff": backoff,
        "send_seconds": duration,
        "elapsed_seconds": round(elapsed, 1),
        **summarize(cohorts["main"], elapsed),
        "server_stages": stage_report(before, after),
        **gpu.summary(),
    }
    if storm_users:
        level["storm_users"] = storm_users
        level["storm"] = summarize(cohorts["storm"], elapsed)
    return level


async def run_burst(base_url, tokens, questions, size) -> dict:
    async with httpx.AsyncClient(base_url=base_url, timeout=120) as client:
        started = time.monotonic()
        results = await asyncio.gather(
            *(
                ask_once(client, tokens[i % len(tokens)], random.choice(questions))
                for i in range(size)
            )
        )
        elapsed = time.monotonic() - started
    rejected = [r["ms"] for r in results if r["code"] in (429, 503)]
    return {
        "burst": size,
        **summarize(list(results), elapsed),
        "rejection_ms_max": round(max(rejected), 1) if rejected else None,
        "wall_seconds": round(elapsed, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--levels", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument("--duration", type=float, default=90.0)
    parser.add_argument("--burst", type=int)
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument("--storm-users", type=int, default=0)
    parser.add_argument("--label", required=True)
    parser.add_argument("--server-note", default="")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--no-backoff",
        action="store_true",
        help="Every user retries rejected requests at once (retry storm)",
    )
    args = parser.parse_args()

    random.seed(args.seed)
    questions = [r["question"] for r in load_dataset()]
    tokens = [
        issue_token(f"{name}@{DOMAIN}", 120) for name, *_ in load_test_users(args.users)
    ]
    needed = max(args.levels) + args.storm_users
    if not args.burst and needed > len(tokens):
        parser.error(f"needs {needed} identities; raise --users")

    if args.burst:
        report = {
            "burst": asyncio.run(
                run_burst(args.base_url, tokens, questions, args.burst)
            )
        }
        print(
            json.dumps(
                {k: v for k, v in report["burst"].items() if k != "latencies_ms"}
            )
        )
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
                    args.storm_users,
                )
            )
            levels.append(level)
            print(json.dumps({k: v for k, v in level.items() if k != "latencies_ms"}))
        report = {"levels": levels}

    report |= {
        "label": args.label,
        "server_note": args.server_note,
        "command": " ".join(
            f"--{k.replace('_', '-')} {v}" for k, v in vars(args).items() if v
        ),
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    out = RESULTS / f"load_{args.label}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
