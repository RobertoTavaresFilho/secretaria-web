import json

import pytest

from apps.whatsapp import tasks
from apps.whatsapp.models import WebhookEvent, WhatsAppConnection
from apps.whatsapp.tests import factories
from apps.whatsapp.tests.factories import cloud_payload, sample_payload, sign, text_message

URL = "/api/whatsapp/webhook/"


@pytest.fixture
def connection(tenants):
    return WhatsAppConnection.objects.create(
        restaurant=tenants[0], phone_number_id="PNID1", waba_id="W1",
        display_phone="+55 11 3000-0000", token_encrypted="x")


@pytest.fixture
def scheduled(monkeypatch):
    calls = []
    monkeypatch.setattr(tasks.process_webhook_event, "delay", calls.append)
    return calls


@pytest.fixture
def signed_post(client, django_capture_on_commit_callbacks):
    """POST helper that also runs on_commit hooks (the test transaction never commits)."""
    def _post(payload, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return factories.signed_post(client, payload, **kwargs)
    return _post


def test_verify_challenge_ok_and_wrong_token_403(client):
    ok = client.get(URL, {"hub.mode": "subscribe", "hub.verify_token": "dev-verify-token",
                          "hub.challenge": "12345"})
    assert ok.status_code == 200
    assert ok.content == b"12345"
    assert ok["Content-Type"].startswith("text/plain")
    bad = client.get(URL, {"hub.mode": "subscribe", "hub.verify_token": "nope",
                           "hub.challenge": "12345"})
    assert bad.status_code == 403


@pytest.mark.django_db
def test_valid_signature_persists_one_event_per_message_and_status(
        signed_post, connection, scheduled):
    response = signed_post(sample_payload())
    assert response.status_code == 200
    assert response.json() == {"received": 3}
    assert set(WebhookEvent.objects.values_list("event_key", flat=True)) == {
        "msg:wamid.A", "msg:wamid.B", "status:wamid.OUT1:delivered"}
    event = WebhookEvent.objects.get(event_key="msg:wamid.A")
    assert event.restaurant == connection.restaurant
    assert event.payload["message"]["text"]["body"] == "oi"
    assert event.payload["contact"]["wa_id"] == "5511999990001"
    assert len(scheduled) == 3


@pytest.mark.django_db
def test_redelivered_batch_creates_each_message_once(client, signed_post, connection, scheduled):
    payload = sample_payload()
    signed_post(payload)
    second = signed_post(payload)
    assert second.status_code == 200
    assert WebhookEvent.objects.count() == 3
    assert len(scheduled) == 3


@pytest.mark.django_db
@pytest.mark.parametrize("case", ["no_header", "wrong_secret", "bad_json", "too_big"])
def test_rejects_oversized_or_malformed_body(client, signed_post, connection, scheduled, case):
    body = json.dumps(sample_payload()).encode()
    if case == "no_header":
        response = client.post(URL, data=body, content_type="application/json")
        expected = 403
    elif case == "wrong_secret":
        response = signed_post(sample_payload(), secret="other")
        expected = 403
    elif case == "bad_json":
        response = signed_post(b"{not json")
        expected = 400
    else:
        big = b" " * (1_048_576 + 1)
        response = client.post(URL, data=big, content_type="application/json",
                               HTTP_X_HUB_SIGNATURE_256=sign(big))
        expected = 413
    assert response.status_code == expected
    assert WebhookEvent.objects.count() == 0
    assert scheduled == []


@pytest.mark.django_db
def test_non_object_json_is_400(client, signed_post, connection):
    assert signed_post(b"[1, 2]").status_code == 400
    assert WebhookEvent.objects.count() == 0


@pytest.mark.django_db
def test_unknown_phone_number_is_ignored_not_error(client, signed_post, scheduled):
    response = signed_post(cloud_payload("UNKNOWN", messages=[text_message("wamid.X")]))
    assert response.status_code == 200
    event = WebhookEvent.objects.get()
    assert event.status == "ignored"
    assert event.restaurant is None
    assert event.phone_number_id == "UNKNOWN"
    assert scheduled == []


@pytest.mark.django_db
def test_events_resolved_to_right_restaurant(client, signed_post, tenants, scheduled):
    for restaurant, pnid in zip(tenants, ["P1", "P2"], strict=True):
        WhatsAppConnection.objects.create(
            restaurant=restaurant, phone_number_id=pnid, waba_id="W", display_phone="x",
            token_encrypted="x")
    signed_post(cloud_payload("P1", messages=[text_message("wamid.1")]))
    signed_post(cloud_payload("P2", messages=[text_message("wamid.2")]))
    assert WebhookEvent.objects.get(event_key="msg:wamid.1").restaurant == tenants[0]
    assert WebhookEvent.objects.get(event_key="msg:wamid.2").restaurant == tenants[1]


@pytest.mark.django_db
def test_events_saved_for_disconnected_connection(client, signed_post, connection, scheduled):
    connection.status = WhatsAppConnection.Status.DISCONNECTED
    connection.save()
    signed_post(cloud_payload("PNID1", messages=[text_message("wamid.D")]))
    event = WebhookEvent.objects.get()
    assert event.status == "received"
    assert event.restaurant == connection.restaurant
    assert len(scheduled) == 1


@pytest.mark.django_db
def test_broker_down_still_returns_200_and_keeps_event(client, signed_post, connection,
                                                       monkeypatch):
    def boom(event_id):
        raise ConnectionError("broker down")

    monkeypatch.setattr(tasks.process_webhook_event, "delay", boom)
    response = signed_post(cloud_payload("PNID1", messages=[text_message("wamid.Q")]))
    assert response.status_code == 200
    assert WebhookEvent.objects.get(event_key="msg:wamid.Q").status == "received"


@pytest.mark.django_db
@pytest.mark.parametrize("pnid", [None, "", 123, "9" * 65])
def test_invalid_phone_number_id_is_skipped_not_500(client, signed_post, connection, pnid):
    response = signed_post(cloud_payload(pnid, messages=[text_message("wamid.P")]))
    assert response.status_code == 200
    assert response.json() == {"received": 0}
    assert WebhookEvent.objects.count() == 0


@pytest.mark.django_db
def test_throttle_cache_down_fails_open_and_keeps_event(client, signed_post, connection,
                                                        scheduled, monkeypatch, caplog):
    from apps.whatsapp.api.webhook import WebhookThrottle

    def cache_down(*args, **kwargs):
        raise ConnectionError("redis://user:pass@cache down")

    monkeypatch.setattr(WebhookThrottle.cache, "get", cache_down)
    response = signed_post(cloud_payload("PNID1", messages=[text_message("wamid.R")]))
    assert response.status_code == 200
    assert WebhookEvent.objects.get(event_key="msg:wamid.R").status == "received"
    assert "ConnectionError" in caplog.text
    assert "redis://" not in caplog.text
