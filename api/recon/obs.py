"""Structured logs. Every line is one JSON object on stdout with a request id, so
journald, Docker or any log shipper can filter by it without parsing text.

    log("run_finished", run_id="run-1a2b", status="complete")

The request id comes from the X-Request-ID header (nginx sets one) or is made up
here, and is returned in the response header so a user can quote it.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

REQUEST_ID: ContextVar[str | None] = ContextVar("request_id", default=None)
LOGGER = logging.getLogger("recon")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "event": getattr(record, "event", record.getMessage()),
            "request_id": REQUEST_ID.get(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info).splitlines()[-1]
        return json.dumps(line, default=str)


def setup_logging() -> None:
    """Send our logs and uvicorn's error log through the JSON formatter. Safe to call twice.
    RECON_LOG_STREAM=stderr keeps stdout clean when stdout is a protocol channel (MCP over stdio)."""
    handler = logging.StreamHandler(sys.stderr if os.environ.get("RECON_LOG_STREAM") == "stderr" else sys.stdout)
    handler.setFormatter(JsonFormatter())
    for name in ("recon", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers = [handler]
        lg.setLevel(logging.INFO)
        lg.propagate = False


def log(event: str, level: int = logging.INFO, exc_info: bool = False, **fields) -> None:
    LOGGER.log(level, event, extra={"event": event, "fields": fields}, exc_info=exc_info)


def new_request_id(header: str | None) -> str:
    # Accept a caller's id only if it looks sane, so a header cannot inject junk into the logs.
    if header and len(header) <= 64 and header.replace("-", "").isalnum():
        return header
    return uuid.uuid4().hex[:16]


class Timer:
    def __init__(self) -> None:
        self.start = time.perf_counter()

    @property
    def ms(self) -> int:
        return int((time.perf_counter() - self.start) * 1000)
