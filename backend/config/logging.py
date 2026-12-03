"""JSON logging with conservative redaction for common secret formats."""
import json
import logging
import re
from datetime import datetime, timezone

_SENSITIVE_ASSIGNMENT = re.compile(
    r"(?i)(password|token|secret[_-]?key|cookie|authorization)(\s*[=:]\s*)((?:bearer\s+)?[^\s,;]+)"
)
_BEARER = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*")


def _redact(value):
    if isinstance(value, dict):
        return {
            key: "[REDACTED]"
            if re.search(r"(?i)password|token|secret|cookie|authorization", str(key))
            else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        value = _BEARER.sub(r"\1[REDACTED]", value)
        return _SENSITIVE_ASSIGNMENT.sub(r"\1\2[REDACTED]", value)
    return value


class RedactSensitiveDataFilter(logging.Filter):
    def filter(self, record):
        record.msg = _redact(record.getMessage())
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name in ("request_id", "event", "tenant_id"):
            if hasattr(record, name):
                entry[name] = _redact(getattr(record, name))
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)
