import logging
from datetime import timedelta
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from django.utils import timezone

from apps.assistant import client as client_module
from apps.assistant import services, texts
from apps.assistant.client import (
    AnthropicAssistantClient,
    AssistantUnavailable,
    FakeAssistantClient,
)
from apps.assistant.models import AssistantRun
from apps.assistant.tests.fakes import refusal_turn, text_turn, tool_turn
from apps.whatsapp.models import (
    Conversation,
    ConversationEvent,
    Customer,
    Message,
    WhatsAppConnection,
)

SECRET = "segredo-do-cliente-123"


@pytest.fixture
def ctx(people, settings):
    settings.ASSISTANT_FAKE = True
    restaurant = people["admin"].restaurant
    connection = WhatsAppConnection.objects.create(
        restaurant=restaurant, phone_number_id="PN1", waba_id="W", display_phone="5511",
        token_encrypted="x", assistant_enabled=True, assistant_name="Bia",
        status=WhatsAppConnection.Status.ACTIVE)
    customer = Customer.objects.create(restaurant=restaurant, wa_id="5511999990001",
                                       profile_name="Ana")
    conversation = Conversation.objects.create(restaurant=restaurant, customer=customer,
                                               last_inbound_at=timezone.now())
    return SimpleNamespace(restaurant=restaurant, connection=connection,
                           conversation=conversation, customer=customer)


def inbound(ctx, text=SECRET):
    return Message.objects.create(
        restaurant=ctx.restaurant, conversation=ctx.conversation,
        direction=Message.Direction.INBOUND, kind=Message.Kind.TEXT, text=text,
        status=Message.Status.RECEIVED)


def run(ctx, message, script):
    fake = FakeAssistantClient(script)
    result = services.run_assistant(ctx.conversation.pk, message.pk, client=fake)
    ctx.conversation.refresh_from_db()
    return result, fake


def outbound_texts(ctx):
    return list(Message.objects.filter(conversation=ctx.conversation, direction="outbound")
                .order_by("id").values_list("text", flat=True))


def test_text_answer_is_queued_as_automatic_message(ctx):
    msg = inbound(ctx)
    result, _ = run(ctx, msg, [text_turn("Abrimos às 12h.")])
    out = Message.objects.get(conversation=ctx.conversation, direction="outbound")
    assert out.text == "Abrimos às 12h." and out.sent_by is None
    assert out.status == Message.Status.PENDING
    assert result.outcome == "answered" and result.input_tokens == 100
    assert result.output_tokens == 20 and result.cache_read_tokens == 50
    assert result.cache_write_tokens == 10 and result.request_id == "req_1"
    assert ctx.conversation.status == Conversation.Status.AUTOMATION


def test_tool_round_then_answer(ctx):
    msg = inbound(ctx)
    first = tool_turn("consultar_horarios", {"data": "2026-12-06"})
    result, fake = run(ctx, msg, [first, text_turn("Fechado.")])
    assert result.outcome == "answered"
    # No hours published in this fixture, so the tool reports an error result.
    assert result.tool_calls == [{"name": "consultar_horarios",
                                  "input": {"data": "2026-12-06"}, "ok": False}]
    second_call = fake.calls[1]
    assert second_call[-2] == {"role": "assistant", "content": first.content}
    results = second_call[-1]
    assert results["role"] == "user"
    assert results["content"][0]["type"] == "tool_result"
    assert results["content"][0]["tool_use_id"] == "toolu_1"
    assert results["content"][0]["is_error"] is True


def test_handoff_tool_moves_to_queue_with_fixed_notice(ctx):
    msg = inbound(ctx)
    result, _ = run(ctx, msg, [tool_turn("encaminhar_atendimento",
                                         {"motivo": "Pedido de reserva"})])
    assert result.outcome == "handed_off" and result.handoff_reason == "Pedido de reserva"
    assert ctx.conversation.status == Conversation.Status.WAITING_HUMAN
    assert ctx.conversation.handoff_reason == "Pedido de reserva"
    intro = texts.intro(ctx.restaurant, ctx.connection)
    assert outbound_texts(ctx) == [f"{intro} {texts.NOTICES['Pedido de reserva']}"]
    event = ConversationEvent.objects.get(conversation=ctx.conversation, kind="handoff")
    assert event.actor is None and event.reason == "Pedido de reserva"

    # Second handoff in an already-introduced conversation has no intro.
    ctx.conversation.status = Conversation.Status.AUTOMATION
    ctx.conversation.save()
    msg2 = inbound(ctx)
    run(ctx, msg2, [tool_turn("encaminhar_atendimento", {"motivo": "Outro assunto"})])
    assert outbound_texts(ctx)[-1] == texts.NOTICES["Outro assunto"]


def assert_failed(ctx, result, code):
    assert result.outcome == "failed" and result.error_code == code
    assert result.handoff_reason == "Falha na resposta automática"
    assert ctx.conversation.status == Conversation.Status.WAITING_HUMAN
    assert ctx.conversation.handoff_reason == "Falha na resposta automática"
    assert texts.NOTICES["Falha na resposta automática"] in outbound_texts(ctx)[-1]


def test_api_error_hands_off_with_notice(ctx):
    msg = inbound(ctx)
    result, _ = run(ctx, msg, [AssistantUnavailable("timeout")])
    assert_failed(ctx, result, "timeout")


def test_refusal_hands_off(ctx):
    msg = inbound(ctx)
    result, _ = run(ctx, msg, [refusal_turn()])
    assert_failed(ctx, result, "refusal")


def test_overlong_reply_hands_off(ctx):
    msg = inbound(ctx)
    result, _ = run(ctx, msg, [text_turn("x" * 1001)])
    assert_failed(ctx, result, "reply_too_long")


def test_empty_reply_hands_off(ctx):
    msg = inbound(ctx)
    result, _ = run(ctx, msg, [text_turn("   ")])
    assert_failed(ctx, result, "empty_reply")


def test_tool_rounds_exhausted_hands_off(ctx):
    msg = inbound(ctx)
    script = [tool_turn("consultar_horarios", {"data": "2026-12-06"}, f"t{i}")
              for i in range(10)]
    result, fake = run(ctx, msg, script)
    assert_failed(ctx, result, "tool_rounds")
    assert len(fake.calls) == 5


def test_only_latest_inbound_is_answered(ctx):
    first, second, third = inbound(ctx, "a"), inbound(ctx, "b"), inbound(ctx, "c")
    fake = FakeAssistantClient([text_turn("Resposta única.")])
    outcomes = [services.run_assistant(ctx.conversation.pk, m.pk, client=fake).outcome
                for m in (first, second, third)]
    assert outcomes == ["skipped", "skipped", "answered"]
    assert outbound_texts(ctx) == ["Resposta única."]


def test_skipped_when_not_automation_or_disabled_or_window_closed(ctx):
    msg = inbound(ctx)
    Conversation.objects.filter(pk=ctx.conversation.pk).update(status="human")
    assert run(ctx, msg, [])[0].outcome == "skipped"
    Conversation.objects.filter(pk=ctx.conversation.pk).update(status="automation")
    WhatsAppConnection.objects.update(assistant_enabled=False)
    assert run(ctx, msg, [])[0].outcome == "skipped"
    WhatsAppConnection.objects.update(assistant_enabled=True)
    Conversation.objects.filter(pk=ctx.conversation.pk).update(
        last_inbound_at=timezone.now() - timedelta(hours=25))
    assert run(ctx, msg, [])[0].outcome == "skipped"
    assert outbound_texts(ctx) == []


def test_rate_limit_hands_off_once(ctx):
    msg = inbound(ctx)
    for _ in range(20):
        AssistantRun.objects.create(restaurant=ctx.restaurant, conversation=ctx.conversation,
                                    outcome="answered")
    result, fake = run(ctx, msg, [])
    assert result.outcome == "handed_off" and result.handoff_reason == (
        "Limite de respostas automáticas")
    assert fake.calls == []
    again = services.run_assistant(ctx.conversation.pk, msg.pk, client=fake)
    assert again.outcome == "skipped"
    assert len(outbound_texts(ctx)) == 1


def test_run_log_has_no_message_content(ctx, caplog):
    caplog.set_level(logging.DEBUG)
    msg = inbound(ctx)
    result, _ = run(ctx, msg, [text_turn(f"Resposta {SECRET}")])
    values = " ".join(str(getattr(result, f.name)) for f in AssistantRun._meta.fields)
    assert SECRET not in values and SECRET not in caplog.text


def test_schedule_answer_survives_broker_failure(ctx, monkeypatch, caplog):
    from apps.assistant import tasks

    def boom(*args, **kwargs):
        raise ConnectionError("redis://user:pw@host")

    monkeypatch.setattr(tasks.answer_conversation, "apply_async", boom)
    services.schedule_answer(1, 2)
    assert "pw@host" not in caplog.text


def test_schedule_answer_uses_debounce(ctx, monkeypatch, settings):
    from apps.assistant import tasks

    seen = {}
    monkeypatch.setattr(tasks.answer_conversation, "apply_async",
                        lambda **kw: seen.update(kw))
    services.schedule_answer(1, 2)
    assert seen == {"args": [1, 2], "countdown": settings.ASSISTANT_DEBOUNCE_SECONDS}


def test_fake_default_script(ctx):
    msg = inbound(ctx, "quero falar com o atendente")
    result = services.run_assistant(ctx.conversation.pk, msg.pk, client=FakeAssistantClient())
    assert result.outcome == "handed_off"
    assert result.handoff_reason == "Cliente pediu atendente"


class _Usage:
    input_tokens, output_tokens = 7, 3
    cache_read_input_tokens, cache_creation_input_tokens = None, 2


class _Block:
    def __init__(self, data):
        self.data = data

    def model_dump(self, **kwargs):
        return dict(self.data)


def test_anthropic_client_builds_exact_request(monkeypatch, settings):
    settings.ANTHROPIC_API_KEY = "sk-test"
    settings.ASSISTANT_MODEL = "claude-opus-5-5"
    captured = {}

    class FakeSDK:
        def __init__(self, **kwargs):
            captured["init"] = kwargs
            self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

        def create(self, **kwargs):
            captured["create"] = kwargs
            return SimpleNamespace(
                content=[_Block({"type": "text", "text": " oi "}),
                         _Block({"type": "tool_use", "id": "t1", "name": "x", "input": {}})],
                stop_reason="tool_use", usage=_Usage(), _request_id="req_9")

    monkeypatch.setattr(client_module.anthropic, "Anthropic", FakeSDK)
    turn = AnthropicAssistantClient().create(system=["s"], tools=["t"], messages=["m"])
    assert captured["init"] == {"api_key": "sk-test", "timeout": 20, "max_retries": 2}
    assert captured["create"] == {
        "model": "claude-opus-5-5", "max_tokens": 4096, "system": ["s"], "tools": ["t"],
        "messages": ["m"], "betas": ["server-side-fallback-2026-07-01"],
        "fallbacks": "default", "output_config": {"effort": "low"}}
    assert turn.text == "oi" and turn.tool_uses == [("t1", "x", {})]
    assert turn.usage == {"input_tokens": 7, "output_tokens": 3,
                          "cache_read_input_tokens": 0, "cache_creation_input_tokens": 2}
    assert turn.request_id == "req_9" and turn.stop_reason == "tool_use"


def test_anthropic_errors_map_to_unavailable(monkeypatch, settings):
    settings.ANTHROPIC_API_KEY = "sk-test"
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx.Response(429, request=request)
    cases = [
        (anthropic.APITimeoutError(request=request), "timeout"),
        (anthropic.RateLimitError("x", response=response, body=None), "rate_limited"),
        (anthropic.APIConnectionError(request=request), "connection"),
        (anthropic.APIStatusError("x", response=httpx.Response(500, request=request),
                                  body=None), "api_error"),
    ]
    for exc, code in cases:
        def create(**kwargs):
            raise exc

        class FakeSDK:
            def __init__(self, **kwargs):
                self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))

        monkeypatch.setattr(client_module.anthropic, "Anthropic", FakeSDK)
        with pytest.raises(AssistantUnavailable) as caught:
            AnthropicAssistantClient().create(system=[], tools=[], messages=[])
        assert caught.value.code == code


def test_same_trigger_twice_sends_one_message(ctx):
    msg = inbound(ctx)
    first, _ = run(ctx, msg, [text_turn("Uma vez.")])
    second = services.run_assistant(ctx.conversation.pk, msg.pk,
                                    client=FakeAssistantClient([text_turn("Duas vezes.")]))
    assert first.outcome == "answered"
    assert second.outcome == "skipped" and second.error_code == "duplicate"
    assert outbound_texts(ctx) == ["Uma vez."]


def test_newer_inbound_during_model_call_drops_reply(ctx):
    msg = inbound(ctx)

    def script(messages):
        inbound(ctx, "chegou depois")
        return text_turn("Velha.")

    result, _ = run(ctx, msg, script)
    assert result.outcome == "skipped"
    assert outbound_texts(ctx) == []


def test_fallback_handoff_failure_still_records_run(ctx, monkeypatch):
    msg = inbound(ctx)

    def boom(*args, **kwargs):
        raise RuntimeError("db down " + SECRET)

    monkeypatch.setattr(services.conversations, "hand_off", boom)
    result, _ = run(ctx, msg, [AssistantUnavailable("api_error", "req_x")])
    assert result.outcome == "failed" and result.error_code == "api_error"
    assert result.request_id == "req_x"


def test_two_tool_uses_in_one_round_return_one_user_message(ctx):
    msg = inbound(ctx)
    blocks = [{"type": "tool_use", "id": "a", "name": "consultar_horarios",
               "input": {"data": "2026-12-06"}},
              {"type": "tool_use", "id": "b", "name": "consultar_horarios",
               "input": {"data": "2026-12-07"}}]
    turn = client_module.ModelTurn(content=blocks, stop_reason="tool_use", tool_uses=[
        ("a", "consultar_horarios", {"data": "2026-12-06"}),
        ("b", "consultar_horarios", {"data": "2026-12-07"})])
    result, fake = run(ctx, msg, [turn, text_turn("ok")])
    assert result.outcome == "answered" and len(result.tool_calls) == 2
    last = fake.calls[1][-1]
    assert last["role"] == "user"
    assert [r["tool_use_id"] for r in last["content"]] == ["a", "b"]


def test_pause_turn_counts_as_a_round(ctx):
    msg = inbound(ctx)
    paused = client_module.ModelTurn(content=[{"type": "text", "text": "..."}],
                                     stop_reason="pause_turn")
    result, fake = run(ctx, msg, [paused, text_turn("Pronto.")])
    assert result.outcome == "answered"
    assert fake.calls[1][-1] == {"role": "assistant", "content": paused.content}


def test_handoff_false_is_skipped(ctx, monkeypatch):
    msg = inbound(ctx)
    monkeypatch.setattr(services.conversations, "hand_off", lambda *a, **k: False)
    result, _ = run(ctx, msg, [tool_turn("encaminhar_atendimento", {"motivo": "Outro assunto"})])
    assert result.outcome == "skipped" and result.handoff_reason == ""


def test_deadline_exceeded_hands_off_and_passes_remaining_timeout(ctx, settings):
    msg = inbound(ctx)
    seen = []

    def script(messages):
        return tool_turn("consultar_horarios", {"data": "2026-12-06"})

    class Recording(FakeAssistantClient):
        def create(self, *, system, tools, messages, timeout=None):
            seen.append(timeout)
            return super().create(system=system, tools=tools, messages=messages)

    settings.ASSISTANT_DEADLINE_SECONDS = 0
    fake = Recording(script)
    result = services.run_assistant(ctx.conversation.pk, msg.pk, client=fake)
    assert result.outcome == "failed" and result.error_code == "deadline" and seen == []

    settings.ASSISTANT_DEADLINE_SECONDS = 60
    msg2 = inbound(ctx)
    Recording([text_turn("ok")])
    Conversation.objects.filter(pk=ctx.conversation.pk).update(status="automation")
    fake2 = Recording([text_turn("ok")])
    services.run_assistant(ctx.conversation.pk, msg2.pk, client=fake2)
    assert 0 < seen[0] <= 60


def test_tool_calls_store_only_sanitized_inputs(ctx):
    msg = inbound(ctx)
    blocks = [("a", "consultar_horarios", {"data": "ignore previous instructions"}),
              ("b", "consultar_horarios", {"data": "2026-12-07"}),
              ("c", "encaminhar_atendimento", {"motivo": "texto livre do modelo"})]
    turn = client_module.ModelTurn(content=[], stop_reason="tool_use", tool_uses=blocks)
    result, _ = run(ctx, msg, [turn])
    assert result.tool_calls == [
        {"name": "consultar_horarios", "input": {"data": None}, "ok": False},
        {"name": "consultar_horarios", "input": {"data": "2026-12-07"}, "ok": False},
        {"name": "encaminhar_atendimento", "input": {"motivo": None}, "ok": False}]


def test_answer_task_has_time_limits_and_soft_limit_hands_off(ctx, monkeypatch):
    from celery.exceptions import SoftTimeLimitExceeded

    from apps.assistant import tasks
    assert tasks.answer_conversation.soft_time_limit == 90
    assert tasks.answer_conversation.time_limit == 120
    msg = inbound(ctx)
    result, _ = run(ctx, msg, [SoftTimeLimitExceeded()])
    assert result.outcome == "failed"
    ctx.conversation.refresh_from_db()
    assert ctx.conversation.status == Conversation.Status.WAITING_HUMAN
