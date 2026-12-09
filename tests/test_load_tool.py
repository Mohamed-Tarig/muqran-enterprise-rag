"""The load-test tool's arithmetic: the capacity numbers in PERFORMANCE.md
are only as trustworthy as these functions."""

import asyncio
import time

import httpx

from eval.load.run_load import (
    percentile,
    retry_after_seconds,
    stage_report,
    summarize,
    virtual_user,
)
from scripts.dev_identity import load_test_users


def test_percentile_nearest_rank() -> None:
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 50.0
    assert percentile(values, 95) == 95.0
    assert percentile(values, 99) == 99.0
    assert percentile([7.0], 95) == 7.0
    assert percentile([], 95) is None


def _r(code, ms, status=None, reason=None, retry_after=None) -> dict:
    return {
        "code": code,
        "ms": ms,
        "status": status,
        "reason": reason,
        "retry_after": retry_after,
    }


def test_summarize_separates_answers_from_other_200s() -> None:
    results = [
        _r(200, 1000.0, "answered"),
        _r(200, 3000.0, "insufficient_evidence"),
        _r(503, 5.0, reason="capacity", retry_after=5.0),
        _r(0, 2.0, reason="transport:ConnectError"),
    ]
    s = summarize(results, seconds=60)
    assert s["http_200_per_minute"] == 2.0
    assert s["answered_per_minute"] == 1.0
    assert s["latency_ms_p50"] == 1000.0  # rejections do not flatter latency
    assert s["statuses"] == {"answered": 1, "insufficient_evidence": 1}
    assert s["rejection_reasons"] == {"capacity": 1, "transport:ConnectError": 1}
    assert s["rejections_with_retry_after"] == 1
    assert s["status_codes"] == {"200": 2, "503": 1, "0": 1}
    assert s["rejected_rate"] == 0.5


def test_retry_after_parsing_is_bounded() -> None:
    assert retry_after_seconds("5") == 5.0
    assert retry_after_seconds("-3") == 0.0
    assert retry_after_seconds("100000") == 60.0
    assert retry_after_seconds("Wed, 21 Oct 2015 07:28:00 GMT") == 0.0  # past date
    assert retry_after_seconds("soon") is None
    assert retry_after_seconds(None) is None


def test_stage_report_uses_deltas_and_buckets() -> None:
    before = (
        {"queue": (10.0, 5.0)},
        {"queue": {1.0: 5.0, 8.0: 5.0, float("inf"): 5.0}},
    )
    after = (
        {"queue": (66.0, 15.0)},
        {"queue": {1.0: 5.0, 8.0: 15.0, float("inf"): 15.0}},
    )
    report = stage_report(before, after)["queue"]
    assert report == {"count": 10, "mean_ms": 5600.0, "p95_ms_at_most": 8000}


def test_stage_report_flags_a_restarted_server() -> None:
    before = ({"total": (100.0, 50.0)}, {})
    after = ({"total": (3.0, 2.0)}, {})
    assert stage_report(before, after) == {"total": {"error": "counter_reset"}}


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


def test_malformed_and_failed_responses_are_counted_not_raised() -> None:
    from eval.load.run_load import ask_once

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["Authorization"] == "Bearer broken":
            raise httpx.ConnectError("down")
        return httpx.Response(200, text="<html>proxy error</html>")

    async def run() -> tuple[dict, dict]:
        async with _client(handler) as client:
            return (
                await ask_once(client, "ok", "q"),
                await ask_once(client, "broken", "q"),
            )

    malformed, failed = asyncio.run(run())
    assert malformed["code"] == 200 and malformed["status"] == "malformed"
    assert failed["code"] == 0 and failed["reason"] == "transport:ConnectError"
