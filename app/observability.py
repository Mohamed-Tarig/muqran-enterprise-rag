"""Request IDs, structured logs and Prometheus metrics.

Logs and metrics never carry question text, answer text or user emails:
they are read by operators who are not entitled to that content. The full
record lives in ``query_audit``, which has its own access control.
"""

import contextvars
import json
import logging
import time

from prometheus_client import Counter, Histogram

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)

REQUESTS = Counter(
    "muqran_http_requests_total",
    "HTTP requests by route and status code",
    ["route", "status"],
)
ANSWERS = Counter(
    "muqran_answers_total",
    "Answers by outcome status",
    ["status"],
)
ANSWER_WARNINGS = Counter(
    "muqran_answer_warnings_total",
    "Validation warnings raised while answering (prefix before ':')",
    ["warning"],
)
REJECTIONS = Counter(
    "muqran_rejections_total",
    "Requests rejected before answering",
    ["reason"],
)
STAGE_SECONDS = Histogram(
    "muqran_stage_seconds",
    "Latency of each answering stage",
    ["stage"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 13, 20, 30),
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_var.get(),
            "message": record.getMessage(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            entry.update(fields)
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
