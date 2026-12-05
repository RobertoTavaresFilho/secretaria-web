from datetime import timedelta

import pytest
from django.conf import settings
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.whatsapp import tasks
from apps.whatsapp.models import Conversation, ConversationEvent, Customer
from apps.whatsapp.services import conversations as svc

S = Conversation.Status


@pytest.fixture
def conv(tenants):
    customer = Customer.objects.create(restaurant=tenants[0], wa_id="5511999990001")
    return Conversation.objects.create(restaurant=tenants[0], customer=customer,
                                       last_inbound_at=timezone.now())


def assumed(conv, user):
    svc.assume(conv.pk, user)
    conv.refresh_from_db()
    return conv


def alert_events(conv):
    return list(ConversationEvent.objects.filter(conversation=conv, kind="alert")
                .order_by("id").values_list("reason", flat=True))


def test_constants():
    assert svc.ALERT_OWNER_AFTER == timedelta(minutes=30)
    assert svc.ALERT_ALL_AFTER == timedelta(minutes=60)
    assert svc.AUTO_RETURN_AFTER == timedelta(hours=2)


def test_alert_levels_at_30_and_60_minutes(conv, people):
    conv = assumed(conv, people["attendant"])
    start = conv.last_human_activity_at

    assert svc.sweep_inactive(now=start + timedelta(minutes=29)) == {"alerted": 0, "returned": 0}
    conv.refresh_from_db()
    assert conv.alert_level == 0

    assert svc.sweep_inactive(now=start + timedelta(minutes=30)) == {"alerted": 1, "returned": 0}
    conv.refresh_from_db()
    assert conv.alert_level == 1
    assert alert_events(conv) == ["30 min sem atividade"]

    # Same level again: no new event.
    assert svc.sweep_inactive(now=start + timedelta(minutes=45)) == {"alerted": 0, "returned": 0}

    assert svc.sweep_inactive(now=start + timedelta(minutes=60)) == {"alerted": 1, "returned": 0}
    conv.refresh_from_db()
    assert conv.alert_level == 2
    assert conv.status == S.HUMAN
    assert alert_events(conv) == ["30 min sem atividade", "60 min sem atividade"]
    assert svc.sweep_inactive(now=start + timedelta(minutes=90)) == {"alerted": 0, "returned": 0}

    event = ConversationEvent.objects.filter(conversation=conv, kind="alert").last()
    assert event.actor is None
    assert event.from_status == S.HUMAN and event.to_status == S.HUMAN


def test_alert_jumps_straight_to_level_two(conv, people):
    conv = assumed(conv, people["attendant"])
    svc.sweep_inactive(now=conv.last_human_activity_at + timedelta(minutes=70))
    conv.refresh_from_db()
    assert conv.alert_level == 2
    assert alert_events(conv) == ["60 min sem atividade"]


def test_sweep_ignores_conversations_not_in_human(conv, people):
    old = timezone.now() - timedelta(hours=5)
    for status in (S.AUTOMATION, S.WAITING_HUMAN, S.CLOSED):
        Conversation.objects.filter(pk=conv.pk).update(status=status, last_human_activity_at=old)
        assert svc.sweep_inactive() == {"alerted": 0, "returned": 0}
        conv.refresh_from_db()
        assert conv.status == status and conv.alert_level == 0


def test_auto_return_after_two_hours_clears_assignee_and_records_event(conv, people):
    conv = assumed(conv, people["attendant"])
    start = conv.last_human_activity_at

    assert svc.sweep_inactive(now=start + timedelta(hours=1, minutes=59)) == {
        "alerted": 1, "returned": 0}
    assert svc.sweep_inactive(now=start + timedelta(hours=2)) == {"alerted": 0, "returned": 1}
    conv.refresh_from_db()
    assert conv.status == S.AUTOMATION
    assert conv.assigned_to is None
    assert conv.alert_level == 0

    event = ConversationEvent.objects.get(conversation=conv, kind="auto_returned")
    assert event.actor is None
    assert event.from_status == S.HUMAN and event.to_status == S.AUTOMATION
    audit = AuditEvent.objects.get(action="conversation.auto_returned")
    assert audit.actor is None
    assert audit.target_type == "conversation" and audit.target_id == str(conv.pk)

    # Already returned: nothing else happens.
    assert svc.sweep_inactive(now=start + timedelta(hours=3)) == {"alerted": 0, "returned": 0}


def test_activity_resets_alert_and_postpones_return(conv, people):
    conv = assumed(conv, people["attendant"])
    Conversation.objects.filter(pk=conv.pk).update(
        last_human_activity_at=timezone.now() - timedelta(minutes=90))
    svc.sweep_inactive()
    conv.refresh_from_db()
    assert conv.alert_level == 2

    svc.queue_human_reply(conv.pk, people["attendant"], "Já vou verificar.")
    conv.refresh_from_db()
    assert conv.alert_level == 0
    reply_at = conv.last_human_activity_at

    # Two hours after the original activity, but only 50 minutes after the reply.
    assert svc.sweep_inactive(now=reply_at + timedelta(minutes=50)) == {
        "alerted": 1, "returned": 0}
    conv.refresh_from_db()
    assert conv.status == S.HUMAN and conv.alert_level == 1
    assert svc.sweep_inactive(now=reply_at + timedelta(hours=2)) == {"alerted": 0, "returned": 1}


def test_auto_return_does_not_race_a_reply(conv, people):
    conv = assumed(conv, people["attendant"])
    Conversation.objects.filter(pk=conv.pk).update(
        last_human_activity_at=timezone.now() - timedelta(hours=3))
    conv.refresh_from_db()
    seen = conv.last_human_activity_at

    # The reply lands between the sweep's read and its conditional UPDATE.
    svc.queue_human_reply(conv.pk, people["attendant"], "Estou aqui.")
    assert svc.auto_return(conv.pk, seen) is False
    conv.refresh_from_db()
    assert conv.status == S.HUMAN
    assert conv.assigned_to == people["attendant"]
    assert not ConversationEvent.objects.filter(conversation=conv, kind="auto_returned").exists()


@pytest.mark.parametrize("failing", ["raise_alert", "auto_return"])
def test_sweep_continues_after_a_failure_on_one_conversation(tenants, people, failing, monkeypatch,
                                                              caplog):
    bad, good = [Conversation.objects.create(
        restaurant=tenants[0], customer=Customer.objects.create(restaurant=tenants[0], wa_id=wa),
        last_inbound_at=timezone.now()) for wa in ("5511999990011", "5511999990012")]
    for c in (bad, good):
        svc.assume(c.pk, people["attendant"])
    start = timezone.now()
    original = getattr(svc, failing)

    def flaky(pk, *args):
        if pk == bad.pk:
            raise RuntimeError("boom")
        return original(pk, *args)

    monkeypatch.setattr(svc, failing, flaky)
    minutes = 150 if failing == "auto_return" else 30
    result = svc.sweep_inactive(now=start + timedelta(minutes=minutes))

    key = "returned" if failing == "auto_return" else "alerted"
    assert result[key] == 1
    good.refresh_from_db()
    assert good.status == (S.AUTOMATION if failing == "auto_return" else S.HUMAN)
    assert good.alert_level == (0 if failing == "auto_return" else 1)
    assert f"id={bad.pk}" in caplog.text


def test_reply_after_auto_return_is_a_conflict(conv, people):
    conv = assumed(conv, people["attendant"])
    seen = conv.last_human_activity_at
    assert svc.auto_return(conv.pk, seen) is True
    with pytest.raises(svc.ConversationConflict) as exc:
        svc.queue_human_reply(conv.pk, people["attendant"], "Estou aqui.")
    assert exc.value.detail == "Assuma a conversa para responder."


def test_alert_skips_when_activity_changed_after_read(conv, people):
    conv = assumed(conv, people["attendant"])
    Conversation.objects.filter(pk=conv.pk).update(
        last_human_activity_at=timezone.now() - timedelta(minutes=40))
    conv.refresh_from_db()
    seen = conv.last_human_activity_at
    svc.queue_human_reply(conv.pk, people["attendant"], "Oi")
    assert svc.raise_alert(conv.pk, seen, 1) is False
    conv.refresh_from_db()
    assert conv.alert_level == 0
    assert alert_events(conv) == []


def test_sweep_task_and_beat_schedule(conv, people):
    conv = assumed(conv, people["attendant"])
    Conversation.objects.filter(pk=conv.pk).update(
        last_human_activity_at=timezone.now() - timedelta(minutes=35))
    assert tasks.sweep_conversations() == {"alerted": 1, "returned": 0}
    entry = settings.CELERY_BEAT_SCHEDULE["whatsapp-sweep-conversations"]
    assert entry == {"task": "apps.whatsapp.tasks.sweep_conversations", "schedule": 60.0}
