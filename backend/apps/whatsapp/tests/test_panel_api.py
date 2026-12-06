import pytest

from apps.audit.models import AuditEvent
from apps.whatsapp import graph
from apps.whatsapp.models import Conversation, Customer, Message, WebhookEvent, WhatsAppConnection
from apps.whatsapp.services import inbound, mask_phone
from apps.whatsapp.tests.factories import cloud_payload, text_message

BASE = "/api/whatsapp/"
TOKEN = "super-secret-token-123"


def make_connection(restaurant, status="active", **extra):
    conn = WhatsAppConnection(restaurant=restaurant, phone_number_id="PNID1", waba_id="W1",
                              display_phone="+55 11 3000-0000", status=status, **extra)
    conn.set_token(TOKEN)
    conn.save()
    return conn


def make_message(restaurant, wa_id="5585912341234", name="", text="oi", n=0, **extra):
    customer, _ = Customer.objects.get_or_create(
        restaurant=restaurant, wa_id=wa_id, defaults={"profile_name": name})
    conversation, _ = Conversation.objects.get_or_create(restaurant=restaurant, customer=customer)
    return Message.objects.create(restaurant=restaurant, conversation=conversation,
                                  direction="inbound", text=text, **extra)


@pytest.mark.django_db
def test_attendant_403_everywhere(people, client_for):
    make_connection(people["admin"].restaurant)
    client = client_for(people["attendant"])
    assert client.get(BASE).status_code == 403
    patch = client.patch(BASE + "settings/", {"assistant_name": "X"}, format="json")
    assert patch.status_code == 403
    assert client.post(BASE + "disconnect/").status_code == 403
    assert client.get(BASE + "messages/").status_code == 403
    assert AuditEvent.objects.filter(action="authorization.denied",
                                     actor=people["attendant"]).count() == 4
    assert WhatsAppConnection.objects.get().status == "active"


@pytest.mark.django_db
def test_get_without_connection(people, client_for):
    response = client_for(people["admin"]).get(BASE)
    assert response.status_code == 200
    assert response.json() == {"status": "not_connected", "display_phone": None,
                               "failure_reason": "", "assistant_name": "",
                               "welcome_message": "", "welcome_configured": False,
                               "timezone": "America/Sao_Paulo",
                               "assistant_enabled": False, "assistant_available": False}
    assert client_for(people["admin"]).patch(
        BASE + "settings/", {"assistant_name": "X"}, format="json").status_code == 404
    assert client_for(people["admin"]).post(BASE + "disconnect/").status_code == 404


@pytest.mark.django_db
def test_manager_reads_but_cannot_edit_or_disconnect(people, client_for):
    make_connection(people["admin"].restaurant, assistant_name="Bia", welcome_message="Olá!")
    client = client_for(people["manager"])
    body = client.get(BASE).json()
    assert body["status"] == "active"
    assert body["assistant_name"] == "Bia"
    assert body["welcome_configured"] is True
    assert client.get(BASE + "messages/").status_code == 200
    patch = client.patch(BASE + "settings/", {"assistant_name": "X"}, format="json")
    assert patch.status_code == 403
    assert client.post(BASE + "disconnect/").status_code == 403
    conn = WhatsAppConnection.objects.get()
    assert conn.status == "active" and conn.assistant_name == "Bia"


@pytest.mark.django_db
def test_settings_update_audits_fields_and_validates_length(people, client_for):
    make_connection(people["admin"].restaurant, assistant_name="Bia")
    client = client_for(people["admin"])

    bad = client.patch(BASE + "settings/", {"assistant_name": "x" * 61}, format="json")
    assert bad.status_code == 400
    assert WhatsAppConnection.objects.get().assistant_name == "Bia"
    assert not AuditEvent.objects.filter(action="whatsapp.settings_updated").exists()

    bad = client.patch(BASE + "settings/", {"welcome_message": "x" * 1001}, format="json")
    assert bad.status_code == 400

    ok = client.patch(BASE + "settings/",
                      {"welcome_message": "Olá!", "assistant_name": "Nina"}, format="json")
    assert ok.status_code == 200
    assert ok.json()["assistant_name"] == "Nina"
    assert ok.json()["welcome_configured"] is True
    event = AuditEvent.objects.get(action="whatsapp.settings_updated")
    assert event.metadata == {"fields": ["assistant_name", "welcome_message"]}


@pytest.mark.django_db
def test_messages_paginated_newest_first_and_masked(people, client_for):
    restaurant = people["admin"].restaurant
    make_connection(restaurant)
    for i in range(31):
        make_message(restaurant, text=f"m{i}")
    make_message(restaurant, wa_id="5511988880000", name="Maria", text="")
    client = client_for(people["manager"])
    first = client.get(BASE + "messages/").json()
    assert len(first["results"]) == 30
    assert first["next_page"] == 2
    assert first["results"][0]["contact"] == "Maria"
    assert first["results"][1]["text"] == "m30"
    assert first["results"][1]["contact"] == "+55 85 9....-1234"
    assert set(first["results"][0]) == {"id", "direction", "kind", "text", "is_welcome", "contact",
                                        "created_at", "status", "failure_reason",
                                        "transcript"}
    second = client.get(BASE + "messages/?page=2").json()
    assert len(second["results"]) == 2
    assert second["next_page"] is None
    assert client.get(BASE + "messages/?page=abc").json()["results"][0]["contact"] == "Maria"


@pytest.mark.django_db
def test_foreign_tenant_messages_not_visible(people, tenants, client_for):
    make_message(tenants[1], text="segredo")
    body = client_for(people["admin"]).get(BASE + "messages/").json()
    assert body == {"results": [], "next_page": None}


@pytest.mark.django_db
def test_token_never_in_any_response(people, client_for):
    conn = make_connection(people["admin"].restaurant)
    make_message(people["admin"].restaurant)
    client = client_for(people["admin"])
    responses = [client.get(BASE), client.get(BASE + "messages/"),
                 client.patch(BASE + "settings/", {"assistant_name": "N"}, format="json")]
    for response in responses:
        text = response.content.decode()
        assert TOKEN not in text
        assert conn.token_encrypted not in text
        assert "token" not in text


@pytest.mark.django_db
def test_disconnect_then_inbound_still_recorded(people, client_for, settings):
    settings.WHATSAPP_FAKE_GRAPH = True
    graph.FakeGraphClient.sent = []
    restaurant = people["admin"].restaurant
    make_connection(restaurant, welcome_message="Bem-vindo!")
    client = client_for(people["admin"])

    response = client.post(BASE + "disconnect/")
    assert response.status_code == 200
    assert response.json()["status"] == "disconnected"
    assert AuditEvent.objects.filter(action="whatsapp.disconnected").count() == 1
    again = client.post(BASE + "disconnect/")
    assert again.status_code == 400
    assert again.json() == {"detail": "O WhatsApp já está desconectado."}

    payload = cloud_payload(messages=[text_message("wamid.D1", wa_id="5585912341234")])
    for item in inbound.split_payload(payload):
        event = WebhookEvent.objects.create(
            event_key=item["event_key"], phone_number_id=item["phone_number_id"],
            payload=item["payload"], restaurant=restaurant)
        inbound.process_event(event)

    results = client.get(BASE + "messages/").json()["results"]
    assert [r["text"] for r in results if r["direction"] == "inbound"] == ["oi"]
    assert all(r["status"] == "pending" for r in results if r["direction"] == "outbound")
    assert graph.FakeGraphClient.sent == []


@pytest.mark.django_db
def test_status_includes_whatsapp(people, client_for):
    client = client_for(people["admin"])
    assert client.get("/api/config/status/").json()["whatsapp"] == "not_connected"
    make_connection(people["admin"].restaurant, status="failed")
    assert client.get("/api/config/status/").json()["whatsapp"] == "failed"


def test_mask_phone():
    assert mask_phone("5585912341234") == "+55 85 9....-1234"
    assert mask_phone("558591234123") == "+55 85 9....-4123"
    assert mask_phone("551130000000") == "+55 11 3....-0000"
    # other countries / unexpected shapes: never more than the last 4 digits
    assert mask_phone("14155550123") == "....0123"
    assert mask_phone("12345") == "...."
    assert mask_phone("") == "...."
    assert mask_phone(None) == "...."
    assert mask_phone("abc5585912341234") == "...."


@pytest.mark.django_db
def test_overview_includes_restaurant_timezone(people, client_for):
    restaurant = people["admin"].restaurant
    restaurant.timezone = "America/Manaus"
    restaurant.save(update_fields=["timezone"])
    client = client_for(people["admin"])
    assert client.get(BASE).json()["timezone"] == "America/Manaus"
    make_connection(restaurant)
    assert client.get(BASE).json()["timezone"] == "America/Manaus"
    patch = client.patch(BASE + "settings/", {"assistant_name": "N"}, format="json")
    assert patch.json()["timezone"] == "America/Manaus"
    assert client.post(BASE + "disconnect/").json()["timezone"] == "America/Manaus"


@pytest.mark.django_db
def test_foreign_admin_cannot_see_or_change_other_restaurant_connection(people, client_for):
    conn = make_connection(people["admin"].restaurant, assistant_name="Bia",
                           welcome_message="Olá!")
    client = client_for(people["foreign_admin"])

    overview = client.get(BASE)
    assert overview.status_code == 200
    assert overview.json()["status"] == "not_connected"
    assert overview.json()["assistant_name"] == ""
    assert overview.json()["display_phone"] is None

    patch = client.patch(BASE + "settings/", {"assistant_name": "Invasor"}, format="json")
    assert patch.status_code == 404
    assert client.post(BASE + "disconnect/").status_code == 404

    conn.refresh_from_db()
    assert conn.status == "active"
    assert conn.assistant_name == "Bia"
    assert conn.welcome_message == "Olá!"
    assert not AuditEvent.objects.filter(
        action__in=["whatsapp.settings_updated", "whatsapp.disconnected"]).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("page", ["0", "-1", str(10**20), "10001"])
def test_messages_page_out_of_range_is_clamped_not_500(people, client_for, page):
    restaurant = people["admin"].restaurant
    make_connection(restaurant)
    make_message(restaurant, text="único")
    response = client_for(people["admin"]).get(BASE + f"messages/?page={page}")
    assert response.status_code == 200
    body = response.json()
    if int(page) < 1:
        assert [r["text"] for r in body["results"]] == ["único"]
    else:
        assert body["results"] == []
    assert body["next_page"] is None
