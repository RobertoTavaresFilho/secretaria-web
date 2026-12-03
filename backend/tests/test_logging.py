import json
import logging

from config.logging import JsonFormatter, RedactSensitiveDataFilter


def test_json_logging_redacts_secrets_from_messages_and_fields():
    record = logging.LogRecord(
        "test", logging.INFO, __file__, 1,
        "password=%s authorization=%s", ("top-secret", "Bearer abc.def"), None
    )
    record.token = "hidden-token"
    RedactSensitiveDataFilter().filter(record)

    entry = json.loads(JsonFormatter().format(record))

    assert "top-secret" not in entry["message"]
    assert "abc.def" not in entry["message"]
    assert entry["message"] == "password=[REDACTED] authorization=[REDACTED]"
