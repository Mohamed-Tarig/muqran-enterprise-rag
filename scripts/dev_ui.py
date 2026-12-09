"""A browser front end for trying the assistant locally.

DEVELOPMENT ONLY. It plays the part of the identity provider and of the
real client (Teams or a web app signing in through Entra ID): it signs a
token for whichever directory user you pick, with the development private
key, and forwards your question to the API. It listens on 127.0.0.1 only
and must never be deployed.

    uv run uvicorn app.main:app --port 8000            # the API
    uv run python -m scripts.dev_ui                    # then open http://127.0.0.1:8501
"""

import argparse
import time
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from scripts.dev_identity import DIRECTORY, DOMAIN, issue_token

PAGE = Path(__file__).with_name("dev_ui.html")
USERS = {
    name: (display, dept, groups, active)
    for name, display, dept, groups, active in DIRECTORY
}


class AskIn(BaseModel):
    user: str
    question: str = Field(min_length=1, max_length=4000)


class FeedbackIn(BaseModel):
    user: str
    request_id: str
    rating: int


def create_ui(api_url: str) -> FastAPI:
    ui = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    client = httpx.AsyncClient(base_url=api_url, timeout=120)

    def headers(user: str) -> dict:
        if user not in USERS:
            raise HTTPException(400, "Unknown directory user")
        return {"Authorization": f"Bearer {issue_token(f'{user}@{DOMAIN}', 15)}"}

    @ui.get("/", response_class=HTMLResponse)
    def page() -> str:
        return PAGE.read_text(encoding="utf-8")

    @ui.get("/users")
    def users() -> list[dict]:
        return [
            {"user": n, "name": d, "department": dept, "groups": g, "active": a}
            for n, (d, dept, g, a) in USERS.items()
        ]

    @ui.post("/ask")
    async def ask(body: AskIn) -> JSONResponse:
        started = time.perf_counter()
        try:
            response = await client.post(
                "/v1/ask", json={"question": body.question}, headers=headers(body.user)
            )
        except httpx.HTTPError as exc:
            return JSONResponse(
                {
                    "http_status": 0,
                    "error": f"API not reachable at {api_url} ({type(exc).__name__})",
                }
            )
        try:
            payload = response.json()
        except ValueError:
            payload = {"detail": response.text[:300]}
        return JSONResponse(
            {
                "http_status": response.status_code,
                "elapsed_ms": round((time.perf_counter() - started) * 1000),
                "retry_after": response.headers.get("Retry-After"),
                "body": payload,
            }
        )

    @ui.post("/feedback")
    async def feedback(body: FeedbackIn) -> JSONResponse:
        response = await client.post(
            "/v1/feedback",
            json={"request_id": body.request_id, "rating": body.rating},
            headers=headers(body.user),
        )
        return JSONResponse({"http_status": response.status_code})

    @ui.get("/health")
    async def health() -> JSONResponse:
        try:
            ready = (await client.get("/ready")).json()
        except (httpx.HTTPError, ValueError):
            ready = {"status": "unreachable"}
        return JSONResponse(ready)

    return ui


def main() -> None:
    parser = argparse.ArgumentParser(description="Local browser UI (development only)")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()
    print(f"Open http://127.0.0.1:{args.port}  (API: {args.api_url})")
    uvicorn.run(
        create_ui(args.api_url), host="127.0.0.1", port=args.port, log_level="warning"
    )


if __name__ == "__main__":
    main()
