from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.whatsapp.models import Conversation, Customer, Message
from apps.whatsapp.services import mask_phone

BASE = "/api/whatsapp/conversations/"
S = Conversation.Status
RAW = "5585912341234"


def make_conv(restaurant, wa_id=RAW, status=S.WAITING_HUMAN, name="", assigned_to=None,
              inbound_ago=timedelta(minutes=5), **extra):
    customer, _ = Customer.objects.get_or_create(
        restaurant=restaurant, wa_id=wa_id, defaults={"profile_name": name})
    extra.setdefault("waiting_since", timezone.now() if status == S.WAITING_HUMAN else None)
    if status == S.HUMAN:
        extra.setdefault("last_human_activity_at", timezone.now())
    return Conversation.objects.create(
        restaurant=restaurant, customer=customer, status=status, assigned_to=assigned_to,
        last_inbound_at=None if inbound_ago is None else timezone.now() - inbound_ago, **extra)


def msg(conv, text="oi", direction="inbound", **extra):
    return Message.objects.create(restaurant=conv.restaurant, conversation=conv,
                                  direction=direction, text=text, **extra)


@pytest.mark.django_db
def test_list_filters_order_and_counts(people, client_for, django_assert_max_num_queries):
    r = people["admin"].restaurant
    me = people["attendant"]
    late = make_conv(r, "5511900000001", waiting_since=timezone.now())
    early = make_conv(r, "5511900000002", waiting_since=timezone.now() - timedelta(hours=1))
    human_a = make_conv(r, "5511900000003", S.HUMAN, assigned_to=me, alert_level=1)
    human_b = make_conv(r, "5511900000004", S.HUMAN, assigned_to=people["admin"], alert_level=2)
    make_conv(r, "5511900000005", S.HUMAN, assigned_to=people["admin"], alert_level=1)
    auto = make_conv(r, "5511900000006", S.AUTOMATION)
    msg(human_a, "primeira")
    msg(human_b, "x" * 200)
    last_a = msg(human_a, "ultima de A", direction="outbound")
    Message.objects.filter(pk=last_a.pk).update(created_at=timezone.now() + timedelta(minutes=1))
    msg(auto, "", kind="audio")
    for c in (late, early):
        msg(c)
    client = client_for(me)
    with django_assert_max_num_queries(12):
        body = client.get(BASE).json()
    assert body["counts"] == {"waiting_human": 2, "human": 3, "mine_alerts": 1, "all_alerts": 1}
    waiting = client.get(BASE, {"status": "waiting_human"}).json()
    assert [i["id"] for i in waiting["results"]] == [early.pk, late.pk]
    human = client.get(BASE, {"status": "human"}).json()
    # human_a has the newest message (its outbound reply); human_b next; the rest have none.
    assert [i["id"] for i in human["results"]][:2] == [human_a.pk, human_b.pk]
    item = {i["id"]: i for i in human["results"]}[human_a.pk]
    assert item["last_message"]["preview"] == "ultima de A"
    assert item["last_message"]["direction"] == "outbound"
    assert item["assigned_to"] == {"id": me.pk, "name": me.full_name or me.email}
    long_item = {i["id"]: i for i in human["results"]}[human_b.pk]
    assert len(long_item["last_message"]["preview"]) == 80
    auto_item = client.get(BASE, {"status": "automation"}).json()["results"][0]
    assert auto_item["last_message"]["preview"] == "Áudio"
    assert auto_item["contact"] == mask_phone("5511900000006")
    assert client.get(BASE, {"status": "nope"}).status_code == 400
    assert waiting["next_page"] is None


@pytest.mark.django_db
def test_list_pagination(people, client_for):
    r = people["admin"].restaurant
    for n in range(31):
        c = make_conv(r, f"55119000{n:05d}")
        msg(c)
    client = client_for(people["admin"])
    first = client.get(BASE).json()
    assert len(first["results"]) == 30 and first["next_page"] == 2
    second = client.get(BASE, {"page": 2}).json()
    assert len(second["results"]) == 1 and second["next_page"] is None
    assert client.get(BASE, {"page": "abc"}).status_code == 200
    assert client.get(BASE, {"page": 99999999}).json()["results"] == []


@pytest.mark.django_db
def test_foreign_conversation_404_on_every_route(people, client_for, tenants):
    foreign = make_conv(tenants[1], "5511988887777", S.HUMAN, assigned_to=people["foreign_admin"])
    msg(foreign)
    client = client_for(people["admin"])
    assert client.get(f"{BASE}{foreign.pk}/").status_code == 404
    assert client.get(f"{BASE}{foreign.pk}/messages/").status_code == 404
    for action in ("assume", "transfer", "close", "return"):
        assert client.post(f"{BASE}{foreign.pk}/{action}/").status_code == 404, action
    assert client.post(f"{BASE}{foreign.pk}/reply/", {"text": "oi"},
                       format="json").status_code == 404
    foreign.refresh_from_db()
    assert foreign.assigned_to == people["foreign_admin"]
    assert client.get(BASE).json()["results"] == []


@pytest.mark.django_db
def test_unauthenticated_or_no_restaurant_denied(people, client_for, tenants):
    from rest_framework.test import APIClient

    conv = make_conv(tenants[0])
    assert APIClient().get(BASE).status_code in (401, 403)
    assert APIClient().post(f"{BASE}{conv.pk}/assume/").status_code in (401, 403)
    from apps.identity.models import User

    stray = User(email="root@example.com", role=User.Role.ADMIN, is_active=True)
    assert client_for(stray).get(BASE).status_code == 403
    assert client_for(stray).post(f"{BASE}{conv.pk}/assume/").status_code == 403


@pytest.mark.django_db
def test_attendant_can_assume_reply_close_own_but_not_transfer(people, client_for):
    r = people["admin"].restaurant
    att = people["attendant"]
    conv = make_conv(r)
    msg(conv)
    client = client_for(att)
    response = client.post(f"{BASE}{conv.pk}/assume/")
    assert response.status_code == 200
    assert response.json()["status"] == "human"
    assert response.json()["can"]["reply"] is True
    reply = client.post(f"{BASE}{conv.pk}/reply/", {"text": "  Olá!  "}, format="json")
    assert reply.status_code == 201
    assert reply.json()["text"] == "Olá!" and reply.json()["direction"] == "outbound"
    assert reply.json()["sent_by_name"]
    assert client.post(f"{BASE}{conv.pk}/transfer/").status_code == 403
    denied = AuditEvent.objects.filter(action="authorization.denied", actor=att)
    assert denied.filter(metadata__permission="transfer", metadata__method="POST").count() == 1
    assert AuditEvent.objects.filter(action="conversation.replied").count() == 1
    closed = client.post(f"{BASE}{conv.pk}/close/")
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    other = make_conv(r, "5511977776666", S.HUMAN, assigned_to=people["admin"])
    forbidden = client.post(f"{BASE}{other.pk}/close/")
    assert forbidden.status_code == 403 and "detail" in forbidden.json()
    assert denied.filter(metadata__permission="close").count() == 1
    assert client.post(f"{BASE}{other.pk}/return/").status_code == 403
    mgr = client_for(people["manager"]).post(f"{BASE}{other.pk}/transfer/")
    assert mgr.status_code == 200 and mgr.json()["assigned_to"]["id"] == people["manager"].pk
    back = client_for(people["admin"]).post(f"{BASE}{other.pk}/return/")
    assert back.status_code == 200 and back.json()["status"] == "automation"


@pytest.mark.django_db
def test_assume_conflict_returns_409_detail(people, client_for):
    conv = make_conv(people["admin"].restaurant)
    assert client_for(people["admin"]).post(f"{BASE}{conv.pk}/assume/").status_code == 200
    response = client_for(people["attendant"]).post(f"{BASE}{conv.pk}/assume/")
    assert response.status_code == 409
    assert response.json() == {"detail": "Outra pessoa já assumiu esta conversa."}
    again = client_for(people["admin"]).post(f"{BASE}{conv.pk}/assume/")
    assert again.status_code == 409
    assert again.json() == {"detail": "Você já está atendendo esta conversa."}
    nope = client_for(people["attendant"]).post(f"{BASE}{conv.pk}/reply/", {"text": "oi"},
                                                format="json")
    assert nope.status_code == 409
    assert nope.json() == {"detail": "Outra pessoa está atendendo esta conversa."}


@pytest.mark.django_db
@pytest.mark.parametrize("payload,inbound_ago", [
    ({"text": "oi"}, timedelta(hours=25)),
    ({"text": "oi"}, None),
    ({"text": "   "}, timedelta(minutes=1)),
    ({}, timedelta(minutes=1)),
    ({"text": "x" * 4097}, timedelta(minutes=1)),
])
def test_reply_outside_window_or_blank_rejected(people, client_for, payload, inbound_ago):
    conv = make_conv(people["admin"].restaurant, status=S.HUMAN, assigned_to=people["attendant"],
                     inbound_ago=inbound_ago)
    before = Message.objects.count()
    response = client_for(people["attendant"]).post(f"{BASE}{conv.pk}/reply/", payload,
                                                    format="json")
    assert response.status_code == 400
    assert response.json()["detail"]
    assert Message.objects.count() == before


@pytest.mark.django_db
def test_detail_can_flags_per_role_and_state(people, client_for):
    r = people["admin"].restaurant
    att, mgr = people["attendant"], people["manager"]
    mine = make_conv(r, "5511900000010", S.HUMAN, assigned_to=att)
    theirs = make_conv(r, "5511900000011", S.HUMAN, assigned_to=mgr)
    waiting = make_conv(r, "5511900000012")
    closed = make_conv(r, "5511900000013", S.CLOSED)

    def can(user, conv):
        return client_for(user).get(f"{BASE}{conv.pk}/").json()["can"]

    assert can(att, mine) == {"assume": False, "transfer": False, "close": True,
                              "return": True, "reply": True}
    assert can(att, theirs) == {"assume": False, "transfer": False, "close": False,
                                "return": False, "reply": False}
    assert can(att, waiting) == {"assume": True, "transfer": False, "close": False,
                                 "return": False, "reply": False}
    assert can(att, closed) == {"assume": True, "transfer": False, "close": False,
                                "return": False, "reply": False}
    assert can(people["admin"], theirs) == {"assume": False, "transfer": True, "close": True,
                                            "return": True, "reply": False}
    assert can(mgr, theirs) == {"assume": False, "transfer": False, "close": True,
                                "return": True, "reply": True}
    assert can(people["admin"], waiting) == {"assume": True, "transfer": False, "close": False,
                                             "return": True, "reply": False}


@pytest.mark.django_db
def test_detail_messages_window_timezone_and_paging(people, client_for):
    r = people["admin"].restaurant
    conv = make_conv(r, name="Maria", status=S.HUMAN, assigned_to=people["attendant"])
    for n in range(55):
        msg(conv, f"m{n}")
    reply = msg(conv, "resposta", direction="outbound", sent_by=people["attendant"])
    client = client_for(people["attendant"])
    body = client.get(f"{BASE}{conv.pk}/").json()
    assert body["contact"] == "Maria"
    assert len(body["messages"]) == 50
    assert body["messages"][-1]["id"] == reply.pk
    assert body["messages"][0]["id"] < body["messages"][-1]["id"]
    assert body["messages"][-1]["sent_by_name"]
    assert body["messages"][0]["sent_by_name"] is None
    assert body["older_page"] == 2
    assert body["window_open"] is True
    assert body["timezone"] == "America/Sao_Paulo"
    older = client.get(f"{BASE}{conv.pk}/messages/", {"page": 2}).json()
    assert [m["text"] for m in older["results"]] == [f"m{n}" for n in range(0, 6)]
    assert older["next_page"] is None
    Conversation.objects.filter(pk=conv.pk).update(
        last_inbound_at=timezone.now() - timedelta(hours=25))
    assert client.get(f"{BASE}{conv.pk}/").json()["window_open"] is False


@pytest.mark.django_db
def test_alert_visibility_owner_then_all(people, client_for):
    r = people["admin"].restaurant
    att = people["attendant"]
    conv = make_conv(r, status=S.HUMAN, assigned_to=att, alert_level=1)

    def visible(user):
        item = client_for(user).get(BASE, {"status": "human"}).json()["results"][0]
        return item["alert_level"], item["alert_visible"]

    assert visible(att) == (1, True)
    assert visible(people["manager"]) == (1, False)
    Conversation.objects.filter(pk=conv.pk).update(alert_level=2)
    assert visible(att) == (2, True)
    assert visible(people["manager"]) == (2, True)
    Conversation.objects.filter(pk=conv.pk).update(alert_level=0)
    assert visible(att) == (0, False)


@pytest.mark.django_db
def test_no_token_or_raw_phone_in_responses(people, client_for):
    from apps.whatsapp.tests.test_panel_api import TOKEN, make_connection

    r = people["admin"].restaurant
    make_connection(r)
    conv = make_conv(r, status=S.HUMAN, assigned_to=people["attendant"])
    msg(conv)
    client = client_for(people["attendant"])
    client.post(f"{BASE}{conv.pk}/reply/", {"text": "ok"}, format="json")
    bodies = [
        client.get(BASE).content, client.get(f"{BASE}{conv.pk}/").content,
        client.get(f"{BASE}{conv.pk}/messages/").content,
        client.post(f"{BASE}{conv.pk}/close/").content,
    ]
    for content in bodies:
        text = content.decode()
        assert RAW not in text
        assert TOKEN not in text
        assert "access_token" not in text and "token" not in text.lower()
