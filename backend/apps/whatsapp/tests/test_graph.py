import json

import httpx
import pytest
from django.conf import settings

from apps.whatsapp.graph import GraphClient, GraphError, classify_error

TOKEN = "EAAB-super-secret-token"


def make_client(handler):
    return GraphClient(TOKEN, "111", http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_celery_runs_eager_in_tests():
    assert settings.CELERY_TASK_ALWAYS_EAGER is True


def test_send_text_returns_wamid_and_posts_expected_body():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"messages": [{"id": "wamid.X"}]})

    assert make_client(handler).send_text("5511999", "oi") == "wamid.X"
    assert seen["url"].endswith("/v21.0/111/messages")
    assert seen["auth"] == f"Bearer {TOKEN}"
    assert seen["body"] == {
        "messaging_product": "whatsapp", "to": "5511999", "type": "text",
        "text": {"body": "oi"},
    }


def test_get_phone_number():
    client = make_client(lambda r: httpx.Response(200, json={"id": "111"}))
    assert client.get_phone_number() == {"id": "111"}


@pytest.mark.parametrize("status,code,kind", [
    (500, None, "temporary"), (429, None, "temporary"), (400, 130429, "temporary"),
    (401, 190, "credential"), (403, 10, "credential"), (400, 200, "credential"),
    (400, 131026, "message"), (400, None, "message"),
])
def test_classify_error_table(status, code, kind):
    assert classify_error(status, code) == kind


def test_transport_error_is_temporary():
    def handler(request):
        raise httpx.ConnectError("boom")

    with pytest.raises(GraphError) as exc:
        make_client(handler).send_text("5511999", "oi")
    assert exc.value.kind == "temporary"


def test_token_never_in_error_detail():
    def handler(request):
        return httpx.Response(401, json={"error": {"message": f"bad {TOKEN}", "code": 190}})

    with pytest.raises(GraphError) as exc:
        make_client(handler).get_phone_number()
    assert exc.value.kind == "credential"
    assert exc.value.code == 190
    assert TOKEN not in str(exc.value)
    assert TOKEN not in exc.value.detail


@pytest.mark.parametrize("body", [[1, 2], "texto", 42, None, {"error": "string"}])
def test_non_object_error_body_is_classified_not_crash(body):
    client = make_client(lambda r: httpx.Response(400, json=body))
    with pytest.raises(GraphError) as exc:
        client.send_text("5511999", "oi")
    assert exc.value.kind == "message"
    assert exc.value.code is None
    assert exc.value.detail == "HTTP 400"
