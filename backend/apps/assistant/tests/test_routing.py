from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.assistant import services
from apps.whatsapp.models import (
    Conversation,
    ConversationEvent,
    Customer,
    Message,
    WebhookEvent,
    WhatsAppConnection,
)
from apps.whatsapp.services import conversations, inbound
from apps.whatsapp.tests.factories import cloud_payload, text_message

S = Conversation.Status


@pytest.fixture
def scheduled(monkeypatch):
    calls = SimpleNamespace(answers=[], transcriptions=[])
    monkeypatch.setattr(services, "schedule_answer",
                        lambda conversation_id, message_id: calls.answers.append(
                            (conversation_id, message_id)))
    monkeypatch.setattr(services, "schedule_transcription",
                        lambda message_id: calls.transcriptions.append(message_id))
    return calls


@pytest.fixture
def ctx(people, settings):
    settings.ASSISTANT_FAKE = True
    restaurant = people["admin"].restaurant
    connection = WhatsAppConnection(
        restaurant=restaurant, phone_number_id="PNID1", waba_id="W", display_phone="5511",
        assistant_enabled=True, assistant_name="Bia", welcome_message="Bem-vindo!",
        status=WhatsAppConnection.Status.ACTIVE)
    connection.set_token("tok")
    connection.save()
    customer = Customer.objects.create(restaurant=restaurant, wa_id="5511999990001")
    conversation = Conversation.objects.create(restaurant=restaurant, customer=customer,
                                               last_inbound_at=timezone.now())
    return SimpleNamespace(restaurant=restaurant, connection=connection, people=people,
                           conversation=conversation, customer=customer)


def make_message(ctx, kind="text", direction="inbound", **kwargs):
    return Message.objects.create(
        restaurant=ctx.restaurant, conversation=ctx.conversation, direction=direction,
        kind=kind, status="received" if direction == "inbound" else "sent", **kwargs)


def route(ctx, message, capture):
    with capture(execute=True):
        result = conversations.route_inbound(ctx.conversation, message)
    ctx.conversation.refresh_from_db()
    return result


def set_status(ctx, status, **fields):
    Conversation.objects.filter(pk=ctx.conversation.pk).update(status=status, **fields)
    ctx.conversation.refresh_from_db()


def outbound_texts(ctx):
    return list(Message.objects.filter(conversation=ctx.conversation, direction="outbound")
                .order_by("id").values_list("text", flat=True))


def test_disabled_assistant_keeps_e4_behavior(ctx, scheduled, django_capture_on_commit_callbacks):
    WhatsAppConnection.objects.update(assistant_enabled=False)
    message = make_message(ctx, text="oi")
    assert route(ctx, message, django_capture_on_commit_callbacks) is True
    assert ctx.conversation.status == S.WAITING_HUMAN
    assert ctx.conversation.handoff_reason == conversations.REASON_NO_AUTOMATION
    assert scheduled.answers == [] and scheduled.transcriptions == []
    event = WebhookEvent.objects.create(
        event_key="msg:wamid.W1", phone_number_id="PNID1", restaurant=ctx.restaurant,
        payload={"message": text_message("wamid.W1", wa_id="5511999990009"),
                 "contact": {}})
    with django_capture_on_commit_callbacks(execute=True):
        inbound.process_event(event)
    other = Conversation.objects.get(customer__wa_id="5511999990009")
    assert Message.objects.get(conversation=other, direction="outbound").text == "Bem-vindo!"


def test_text_in_automation_schedules_answer_not_queue(ctx, scheduled,
                                                       django_capture_on_commit_callbacks):
    message = make_message(ctx, text="oi")
    assert route(ctx, message, django_capture_on_commit_callbacks) is False
    assert ctx.conversation.status == S.AUTOMATION
    assert scheduled.answers == [(ctx.conversation.pk, message.pk)]


def test_welcome_not_sent_when_assistant_active(ctx, scheduled,
                                                django_capture_on_commit_callbacks):
    payload = cloud_payload(messages=[text_message("wamid.W2", wa_id="5511999990008")])
    for item in inbound.split_payload(payload):
        event = WebhookEvent.objects.create(
            event_key=item["event_key"], phone_number_id=item["phone_number_id"],
            payload=item["payload"], restaurant=ctx.restaurant)
    with django_capture_on_commit_callbacks(execute=True):
        inbound.process_event(event)
    other = Conversation.objects.get(customer__wa_id="5511999990008")
    assert other.status == S.AUTOMATION
    assert not Message.objects.filter(conversation=other, direction="outbound").exists()
    assert len(scheduled.answers) == 1


def test_closed_conversation_reopens_in_automation(ctx, scheduled,
                                                   django_capture_on_commit_callbacks):
    set_status(ctx, S.CLOSED)
    message = make_message(ctx, text="oi")
    assert route(ctx, message, django_capture_on_commit_callbacks) is True
    assert ctx.conversation.status == S.AUTOMATION
    event = ConversationEvent.objects.get(conversation=ctx.conversation, kind="reopened")
    assert event.actor is None
    assert (event.from_status, event.to_status) == (S.CLOSED, S.AUTOMATION)
    assert scheduled.answers == [(ctx.conversation.pk, message.pk)]


def test_media_hands_off_with_media_notice_and_intro(ctx, scheduled,
                                                     django_capture_on_commit_callbacks):
    message = make_message(ctx, kind="image")
    assert route(ctx, message, django_capture_on_commit_callbacks) is True
    assert ctx.conversation.status == S.WAITING_HUMAN
    assert ctx.conversation.handoff_reason == "Imagem recebida"
    assert outbound_texts(ctx) == [
        f"Olá! Eu sou a Bia, assistente virtual do {ctx.restaurant.name}. "
        "Recebi sua imagem. Vou encaminhar para um funcionário do restaurante."]
    assert scheduled.answers == []


def test_other_kind_hands_off_with_no_answer_reason(ctx, scheduled,
                                                    django_capture_on_commit_callbacks):
    message = make_message(ctx, kind="other")
    route(ctx, message, django_capture_on_commit_callbacks)
    assert ctx.conversation.handoff_reason == "Sem resposta na base"
    assert "Não tenho essa informação com certeza" in outbound_texts(ctx)[0]


def test_audio_in_automation_schedules_transcription(ctx, scheduled,
                                                     django_capture_on_commit_callbacks):
    message = make_message(ctx, kind="audio", media_id="M1")
    assert route(ctx, message, django_capture_on_commit_callbacks) is False
    assert ctx.conversation.status == S.AUTOMATION
    assert scheduled.transcriptions == [message.pk] and scheduled.answers == []


def test_audio_in_human_only_transcribes(ctx, scheduled, django_capture_on_commit_callbacks):
    set_status(ctx, S.HUMAN, assigned_to=ctx.people["attendant"])
    audio = make_message(ctx, kind="audio", media_id="M1")
    route(ctx, audio, django_capture_on_commit_callbacks)
    text = make_message(ctx, text="oi")
    route(ctx, text, django_capture_on_commit_callbacks)
    image = make_message(ctx, kind="image")
    route(ctx, image, django_capture_on_commit_callbacks)
    assert ctx.conversation.status == S.HUMAN
    assert scheduled.transcriptions == [audio.pk] and scheduled.answers == []
    assert outbound_texts(ctx) == []


def give_back(ctx, capture, **kwargs):
    set_status(ctx, S.HUMAN, assigned_to=ctx.people["attendant"],
               last_human_activity_at=timezone.now(), **kwargs)
    with capture(execute=True):
        conversations.return_to_automation(ctx.conversation.pk, ctx.people["manager"])


def test_return_answers_pending_inbound(ctx, scheduled, django_capture_on_commit_callbacks):
    last = make_message(ctx, text="oi")
    give_back(ctx, django_capture_on_commit_callbacks)
    assert scheduled.answers == [(ctx.conversation.pk, last.pk)]


def test_return_with_staff_last_message_does_not_answer(ctx, scheduled,
                                                        django_capture_on_commit_callbacks):
    make_message(ctx, text="oi")
    make_message(ctx, direction="outbound", text="Já vamos")
    give_back(ctx, django_capture_on_commit_callbacks)
    assert scheduled.answers == []


def test_return_with_stale_inbound_does_not_answer(ctx, scheduled,
                                                   django_capture_on_commit_callbacks):
    make_message(ctx, text="oi")
    give_back(ctx, django_capture_on_commit_callbacks,
              last_inbound_at=timezone.now() - timedelta(hours=25))
    assert scheduled.answers == []


def test_auto_return_answers_pending_inbound(ctx, scheduled, django_capture_on_commit_callbacks):
    last = make_message(ctx, text="oi")
    seen = timezone.now() - timedelta(hours=3)
    set_status(ctx, S.HUMAN, assigned_to=ctx.people["attendant"], last_human_activity_at=seen)
    with django_capture_on_commit_callbacks(execute=True):
        assert conversations.auto_return(ctx.conversation.pk, seen) is True
    assert scheduled.answers == [(ctx.conversation.pk, last.pk)]


def test_return_with_assistant_off_does_not_answer(ctx, scheduled,
                                                   django_capture_on_commit_callbacks):
    WhatsAppConnection.objects.update(assistant_enabled=False)
    make_message(ctx, text="oi")
    give_back(ctx, django_capture_on_commit_callbacks)
    assert scheduled.answers == []


def test_close_does_not_schedule(ctx, scheduled, django_capture_on_commit_callbacks):
    make_message(ctx, text="oi")
    set_status(ctx, S.HUMAN, assigned_to=ctx.people["attendant"])
    with django_capture_on_commit_callbacks(execute=True):
        conversations.close(ctx.conversation.pk, ctx.people["manager"])
    assert scheduled.answers == []


def test_return_with_image_or_untranscribed_audio_does_not_answer(
        ctx, scheduled, django_capture_on_commit_callbacks):
    make_message(ctx, kind="image")
    give_back(ctx, django_capture_on_commit_callbacks)
    set_status(ctx, S.AUTOMATION)
    make_message(ctx, kind="audio", media_id="M1")
    give_back(ctx, django_capture_on_commit_callbacks)
    assert scheduled.answers == []


def test_return_with_transcribed_audio_answers(ctx, scheduled,
                                               django_capture_on_commit_callbacks):
    last = make_message(ctx, kind="audio", media_id="M1", transcript="tem mesa?")
    give_back(ctx, django_capture_on_commit_callbacks)
    assert scheduled.answers == [(ctx.conversation.pk, last.pk)]


def test_waiting_human_text_is_only_stored_and_audio_only_transcribes(
        ctx, scheduled, django_capture_on_commit_callbacks):
    set_status(ctx, S.WAITING_HUMAN)
    route(ctx, make_message(ctx, text="oi"), django_capture_on_commit_callbacks)
    assert scheduled.answers == [] and scheduled.transcriptions == []
    audio = make_message(ctx, kind="audio", media_id="M1")
    route(ctx, audio, django_capture_on_commit_callbacks)
    assert scheduled.transcriptions == [audio.pk] and scheduled.answers == []
    assert ctx.conversation.status == S.WAITING_HUMAN


def test_closed_image_reopens_then_hands_off(ctx, scheduled,
                                             django_capture_on_commit_callbacks):
    set_status(ctx, S.CLOSED)
    assert route(ctx, make_message(ctx, kind="image"),
                 django_capture_on_commit_callbacks) is True
    assert ctx.conversation.status == S.WAITING_HUMAN
    kinds = list(ConversationEvent.objects.filter(conversation=ctx.conversation)
                 .order_by("id").values_list("kind", flat=True))
    assert kinds == ["reopened", "handoff"]


def test_intro_not_repeated_once_automatic_message_exists(
        ctx, scheduled, django_capture_on_commit_callbacks):
    make_message(ctx, direction="outbound", text="Abrimos às 12h.")
    route(ctx, make_message(ctx, kind="image"), django_capture_on_commit_callbacks)
    assert outbound_texts(ctx)[-1] == (
        "Recebi sua imagem. Vou encaminhar para um funcionário do restaurante.")


def test_broker_failure_does_not_break_inbound(ctx, monkeypatch,
                                               django_capture_on_commit_callbacks):
    from apps.assistant import tasks

    def boom(*args, **kwargs):
        raise ConnectionError("broker down")

    monkeypatch.setattr(tasks.answer_conversation, "apply_async", boom)
    monkeypatch.setattr(tasks.transcribe_message, "apply_async", boom)
    text = make_message(ctx, text="oi")
    assert route(ctx, text, django_capture_on_commit_callbacks) is False
    audio = make_message(ctx, kind="audio", media_id="M1")
    assert route(ctx, audio, django_capture_on_commit_callbacks) is False
    assert ctx.conversation.status == S.AUTOMATION


@pytest.mark.parametrize("status", ["disconnected", "failed"])
def test_unusable_connection_falls_back_to_queue_and_welcome(
        ctx, scheduled, status, django_capture_on_commit_callbacks):
    WhatsAppConnection.objects.update(status=status)
    message = make_message(ctx, text="oi")
    assert route(ctx, message, django_capture_on_commit_callbacks) is True
    assert ctx.conversation.status == S.WAITING_HUMAN
    assert scheduled.answers == [] and scheduled.transcriptions == []
