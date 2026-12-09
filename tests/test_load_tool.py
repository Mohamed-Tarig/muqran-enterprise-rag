"""The load-test tool's arithmetic: the capacity numbers in PERFORMANCE.md
are only as trustworthy as these functions."""

import asyncio
import time

import httpx

from eval.load.run_load import percentile, stage_means, summarize, virtual_user
from scripts.dev_identity import load_test_users


def test_percentile_nearest_rank() -> None:
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 51.0
    assert percentile(values, 95) == 96.0
    assert percentile(values, 99) == 100.0
    assert percentile([], 95) is None


def test_summarize_counts_only_answers_in_latency() -> None:
    results = [
        {"code": 200, "ms": 1000.0},
        {"code": 200, "ms": 3000.0},
        {"code": 503, "ms": 5.0},
        {"code": 0, "ms": 2.0},
    ]
    s = summarize(results, seconds=60)
    assert s["answers_per_minute"] == 2.0
    assert s["latency_ms_p50"] == 3000.0  # rejections do not flatter latency
    assert s["status_codes"] == {"200": 2, "503": 1, "0": 1}
    assert s["rejected_rate"] == 0.5


def test_stage_means_are_deltas_over_the_run() -> None:
    before = {"generation": (10.0, 5.0)}
    after = {"generation": (16.0, 8.0), "retrieval": (0.3, 3.0)}
    assert stage_means(before, after) == {"generation": 2000.0, "retrieval": 100.0}
    assert stage_means(after, after) == {"generation": None, "retrieval": None}


def test_load_users_are_distinct_active_employees() -> None:
    users = load_test_users(20)
    assert len({u[0] for u in users}) == 20
    assert users[0][0] == "loadtest.01" and users[-1][0] == "loadtest.20"
    assert all(u[3] == ["all_employees"] and u[4] for u in users)


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://t"
    )


def test_virtual_user_honours_retry_after(monkeypatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        raise asyncio.CancelledError  # stop after the first back-off

    monkeypatch.setattr("eval.load.run_load.asyncio.sleep", fake_sleep)

    def reject(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, headers={"Retry-After": "3"}, json={})

    async def run() -> list[dict]:
        results: list[dict] = []
        async with _client(reject) as client:
            try:
                await virtual_user(client, "t", ["q"], float("inf"), results)
            except asyncio.CancelledError:
                pass
        return results

    results = asyncio.run(run())
    assert results[0]["code"] == 503
    assert sleeps == [3.0]


def test_virtual_user_without_backoff_retries_at_once(monkeypatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr("eval.load.run_load.asyncio.sleep", fake_sleep)

    def reject(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, headers={"Retry-After": "3"}, json={})

    async def run() -> list[dict]:
        results: list[dict] = []
        async with _client(reject) as client:
            deadline = time.monotonic() + 0.2
            await virtual_user(client, "t", ["q"], deadline, results, backoff=False)
        return results

    results = asyncio.run(run())
    assert len(results) > 5
    assert sleeps == []
