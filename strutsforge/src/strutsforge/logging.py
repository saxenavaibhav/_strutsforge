"""Structured JSON-lines logging for the StrutsForge orchestrator.

Conventions (architecture.md §5 "Python Orchestrator Conventions"):

* One JSON object per line, written to **stderr**.
* **stdout is reserved for machine-readable command output** — never write log
  or state to stdout, and never use ``print()`` for state.

Each record carries ``ts`` (UTC ISO-8601), ``level``, and ``event``; arbitrary
structured fields may be attached as keyword arguments.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from typing import Any, TextIO

# Closed set of severity levels. Kept small on purpose.
LEVELS: tuple[str, ...] = ("debug", "info", "warning", "error")


class JsonLinesLogger:
    """Emit one JSON object per line to a stream (stderr by default).

    A stream may be injected (e.g. an ``io.StringIO`` in tests). When no stream
    is supplied, ``sys.stderr`` is resolved lazily at write time so that test
    harnesses which temporarily replace ``sys.stderr`` are respected.
    """

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream

    def _resolve_stream(self) -> TextIO:
        return self._stream if self._stream is not None else sys.stderr

    def log(self, level: str, event: str, **fields: Any) -> None:
        record: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "event": event,
        }
        # Explicit fields take precedence over nothing here; reserved keys above
        # are set first so a stray field cannot silently shadow them.
        for key, value in fields.items():
            if key not in ("ts", "level", "event"):
                record[key] = value
        line = json.dumps(record, separators=(",", ":"), default=str)
        stream = self._resolve_stream()
        stream.write(line + "\n")
        stream.flush()

    def debug(self, event: str, **fields: Any) -> None:
        self.log("debug", event, **fields)

    def info(self, event: str, **fields: Any) -> None:
        self.log("info", event, **fields)

    def warning(self, event: str, **fields: Any) -> None:
        self.log("warning", event, **fields)

    def error(self, event: str, **fields: Any) -> None:
        self.log("error", event, **fields)


def get_logger(stream: TextIO | None = None) -> JsonLinesLogger:
    """Return a JSON-lines logger writing to ``stream`` (stderr by default)."""
    return JsonLinesLogger(stream)
