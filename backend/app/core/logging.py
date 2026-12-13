import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

SENSITIVE_PATTERNS = [
    (re.compile(r"(gsk_[A-Za-z0-9]{10,})"), "[REDACTED_GROQ_KEY]"),
    (re.compile(r"(sk-[A-Za-z0-9_\-]{16,})"), "[REDACTED_OPENAI_KEY]"),
    (re.compile(r"(AIza[0-9A-Za-z_\-]{20,})"), "[REDACTED_GEMINI_KEY]"),
    (re.compile(r"(Bearer\s+[A-Za-z0-9\-_\.]+)", re.IGNORECASE), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r'("password"\s*:\s*)"[^"]+"', re.IGNORECASE), r'\1"[REDACTED]"'),
    (re.compile(r'("api_key"\s*:\s*)"[^"]+"', re.IGNORECASE), r'\1"[REDACTED]"'),
]


def redact_sensitive_text(text: str) -> str:
    result = text
    for pattern, replacement in SENSITIVE_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class RedactingJsonFormatter(logging.Formatter):
    """Structured JSON formatter that redacts secrets and tokens."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))
        if hasattr(record, "extra_data") and isinstance(record.extra_data, dict):
            payload["data"] = record.extra_data
        return json.dumps(payload, default=str)


def configure_logging(log_level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingJsonFormatter())
    root.handlers = [handler]


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
