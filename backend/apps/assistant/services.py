"""Answer loop: builds the context, runs the bounded tool loop and delivers or hands off."""
import json
import logging
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from apps.assistant import texts
from apps.assistant.availability import assistant_active
from apps.assistant.client import AssistantUnavailable, get_assistant_client
from apps.assistant.models import AssistantRun
from apps.assistant.prompt import EXCLUDED_STATUSES, build_messages, build_system
from apps.assistant.tools import TOOLS, execute_tool
from apps.assistant.transcription import TranscriptionFailed, get_transcriber
from apps.whatsapp.graph import GraphError, get_graph_client
from apps.whatsapp.models import Conversation, Message, WhatsAppConnection
from apps.whatsapp.services import conversations, outbound

logger = logging.getLogger(__name__)

FAILURE = "Falha na resposta automática"
LIMIT = "Limite de respostas automáticas"
Outcome = AssistantRun.Outcome


class _Failure(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def schedule_answer(conversation_id: int, trigger_message_id: int) -> None:
    """Schedule the debounced answer. Never raises (runs after commit); logs only ids."""
    from apps.assistant.tasks import answer_conversation

    try:
        answer_conversation.apply_async(args=[conversation_id, trigger_message_id],
                                        countdown=settings.ASSISTANT_DEBOUNCE_SECONDS)
    except Exception as exc:
        logger.warning("Could not schedule assistant answer conversation=%s message=%s (%s)",
                       conversation_id, trigger_message_id, type(exc).__name__)


def schedule_transcription(message_id: int) -> None:
    """Queue the audio transcription. Never raises (runs after commit); logs only ids."""
    from apps.assistant.tasks import transcribe_message

    try:
        transcribe_message.apply_async(args=[message_id])
    except Exception as exc:
        logger.warning("Could not schedule transcription message=%s (%s)", message_id,
                       type(exc).__name__)


def _should_skip(conversation, trigger) -> bool:
    if conversation.status != Conversation.Status.AUTOMATION:
        return True
    if trigger is None or not assistant_active(conversation.restaurant):
        return True
    newer = Message.objects.filter(conversation=conversation,
                                   direction=Message.Direction.INBOUND, pk__gt=trigger.pk)
    if newer.exists():
        return True
    last_inbound = conversation.last_inbound_at
    return last_inbound is None or timezone.now() - last_inbound > outbound.WINDOW


def _notice(conversation, connection, reason: str) -> str:
    return with_intro(conversation, connection, texts.NOTICES[reason])


def media_notice(conversation, connection, kind: str) -> str:
    return with_intro(conversation, connection, texts.MEDIA_NOTICES[kind])


def with_intro(conversation, connection, notice: str) -> str:
    """Prefix the presentation when no automatic message was sent in this conversation yet."""
    spoke = Message.objects.filter(conversation=conversation,
                                   direction=Message.Direction.OUTBOUND,
                                   sent_by__isnull=True).exclude(
        status__in=EXCLUDED_STATUSES).exists()
    if not spoke:
        notice = f"{texts.intro(conversation.restaurant, connection)} {notice}"
    return notice


def _loop(conversation, connection, client, state) -> tuple[str, str]:
    """Returns (outcome, handoff_reason). Raises _Failure on any failure."""
    restaurant = conversation.restaurant
    deadline = time.monotonic() + settings.ASSISTANT_DEADLINE_SECONDS
    now = timezone.now()
    today = now.astimezone(ZoneInfo(restaurant.timezone)).date()
    system = build_system(restaurant, connection)
    messages = build_messages(conversation, now)
    for _ in range(settings.ASSISTANT_MAX_TOOL_ROUNDS + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _Failure("deadline")
        try:
            turn = client.create(system=system, tools=TOOLS, messages=messages,
                                 timeout=remaining)
        except AssistantUnavailable as exc:
            state["request_id"] = exc.request_id or state["request_id"]
            raise _Failure(exc.code) from exc
        for key, field in (("input_tokens", "input_tokens"), ("output_tokens", "output_tokens"),
                           ("cache_read_tokens", "cache_read_input_tokens"),
                           ("cache_write_tokens", "cache_creation_input_tokens")):
            state[key] += turn.usage.get(field, 0)
        state["request_id"] = turn.request_id
        if turn.stop_reason == "refusal":
            raise _Failure("refusal")
        if turn.stop_reason in ("tool_use", "pause_turn"):
            if state["rounds"] >= settings.ASSISTANT_MAX_TOOL_ROUNDS:
                raise _Failure("tool_rounds")
            state["rounds"] += 1
            messages.append({"role": "assistant", "content": turn.content})
            if turn.stop_reason == "pause_turn":
                continue
            if not turn.tool_uses:
                raise _Failure("empty_tool_use")
            results, reason = [], None
            for tool_id, name, tool_input in turn.tool_uses:
                outcome = execute_tool(restaurant, name, tool_input, today)
                state["tool_calls"].append(
                    {"name": name, "input": _safe_input(name, tool_input),
                     "ok": not outcome.is_error})
                results.append({"type": "tool_result", "tool_use_id": tool_id,
                                "content": _dump(outcome.result),
                                **({"is_error": True} if outcome.is_error else {})})
                reason = reason or outcome.handoff_reason
            if reason:
                return Outcome.HANDED_OFF, reason
            messages.append({"role": "user", "content": results})
            continue
        if turn.stop_reason != "end_turn":
            raise _Failure("stop_" + turn.stop_reason[:30])
        text = turn.text.strip()
        if not text:
            raise _Failure("empty_reply")
        if len(text) > settings.ASSISTANT_MAX_REPLY_CHARS:
            raise _Failure("reply_too_long")
        return Outcome.ANSWERED, text
    raise _Failure("tool_rounds")


def _safe_input(name: str, tool_input) -> dict:
    """Only validated values are stored: model-chosen free text never reaches the audit log."""
    data = tool_input if isinstance(tool_input, dict) else {}
    if name == "consultar_horarios":
        raw = data.get("data")
        try:
            if not isinstance(raw, str) or len(raw) != 10:
                raise ValueError
            return {"data": datetime.strptime(raw, "%Y-%m-%d").date().isoformat()}
        except ValueError:
            return {"data": None}
    if name == "encaminhar_atendimento":
        reason = data.get("motivo")
        return {"motivo": reason if reason in texts.MODEL_REASONS else None}
    return {}


def _dump(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False)


def run_assistant(conversation_id: int, trigger_message_id: int, *, client=None):
    started = time.monotonic()
    conversation = (Conversation.objects.select_related("restaurant", "customer")
                    .filter(pk=conversation_id).first())
    if conversation is None:
        return None
    trigger = Message.objects.filter(pk=trigger_message_id,
                                     restaurant=conversation.restaurant).first()
    state = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
             "cache_write_tokens": 0, "request_id": "", "tool_calls": [], "rounds": 0}
    outcome, reason, error = Outcome.SKIPPED, "", ""
    connection = WhatsAppConnection.objects.filter(restaurant=conversation.restaurant).first()

    duplicate = trigger is not None and AssistantRun.objects.filter(
        trigger_message=trigger,
        outcome__in=(Outcome.ANSWERED, Outcome.HANDED_OFF, Outcome.FAILED)).exists()
    if duplicate:
        error = "duplicate"
    elif not _should_skip(conversation, trigger):
        hour_ago = timezone.now() - timedelta(hours=1)
        answered = AssistantRun.objects.filter(conversation=conversation,
                                               outcome=Outcome.ANSWERED,
                                               created_at__gte=hour_ago).count()
        try:
            if answered >= settings.ASSISTANT_RATE_LIMIT_PER_HOUR:
                moved = conversations.hand_off(conversation.pk, LIMIT,
                                               _notice(conversation, connection, LIMIT))
                outcome, reason = (Outcome.HANDED_OFF, LIMIT) if moved else (Outcome.SKIPPED, "")
            else:
                client = client or get_assistant_client()
                kind, value = _loop(conversation, connection, client, state)
                if kind == Outcome.ANSWERED:
                    sent = conversations.deliver_assistant_reply(conversation.pk, value, trigger.pk)
                    outcome = Outcome.ANSWERED if sent else Outcome.SKIPPED
                else:
                    moved = conversations.hand_off(conversation.pk, value,
                                                   _notice(conversation, connection, value))
                    outcome, reason = (Outcome.HANDED_OFF, value) if moved else (
                        Outcome.SKIPPED, "")
        except Exception as exc:
            error = exc.code if isinstance(exc, _Failure) else "internal"
            if not isinstance(exc, _Failure):
                logger.error("Assistant failed conversation=%s (%s)", conversation.pk,
                             type(exc).__name__)
            try:
                moved = conversations.hand_off(conversation.pk, FAILURE,
                                               _notice(conversation, connection, FAILURE))
            except Exception as fallback_exc:
                logger.error("Assistant fallback handoff failed conversation=%s (%s)",
                             conversation.pk, type(fallback_exc).__name__)
                moved = True
            outcome, reason = (Outcome.FAILED, FAILURE) if moved else (Outcome.SKIPPED, "")

    run = AssistantRun.objects.create(
        restaurant=conversation.restaurant, conversation=conversation, trigger_message=trigger,
        outcome=outcome, handoff_reason=reason, tool_calls=state["tool_calls"],
        model=settings.ASSISTANT_MODEL, input_tokens=state["input_tokens"],
        output_tokens=state["output_tokens"], cache_read_tokens=state["cache_read_tokens"],
        cache_write_tokens=state["cache_write_tokens"],
        duration_ms=int((time.monotonic() - started) * 1000),
        request_id=state["request_id"][:64], error_code=error)
    logger.info("Assistant run=%s conversation=%s outcome=%s error=%s", run.pk, conversation.pk,
                outcome, error)
    return run


AUDIO = "Áudio sem transcrição"


def transcribe(message_id: int, *, transcriber=None) -> bool:
    """Download, transcribe and store the audio text. In automation with the assistant active:
    success schedules the answer, failure hands off. Never logs content."""
    message = (Message.objects.select_related("conversation__restaurant")
               .filter(pk=message_id, kind=Message.Kind.AUDIO).first())
    if message is None or not message.media_id:
        return False
    if message.transcript:
        return True
    conversation = message.conversation
    connection = WhatsAppConnection.objects.filter(restaurant=conversation.restaurant).first()
    code = ""
    try:
        if connection is None:
            raise TranscriptionFailed("download")
        client = get_graph_client(connection)
        try:
            audio = client.download_media(message.media_id)
        except GraphError as exc:
            raise TranscriptionFailed("download") from exc
        finally:
            client.close()
        text = (transcriber or get_transcriber()).transcribe(audio)
        del audio
    except TranscriptionFailed as exc:
        code = exc.code
    except Exception as exc:
        logger.error("Transcription crashed message=%s (%s)", message_id, type(exc).__name__)
        code = "engine"
    if not code:
        Message.objects.filter(pk=message.pk).update(transcript=text)
    logger.info("Transcription message=%s conversation=%s result=%s", message.pk,
                conversation.pk, code or "ok")
    conversation.refresh_from_db(fields=["status"])
    if conversation.status != Conversation.Status.AUTOMATION or not assistant_active(
            conversation.restaurant):
        return not code
    if not code:
        schedule_answer(conversation.pk, message.pk)
        return True
    conversations.hand_off(conversation.pk, AUDIO, _notice(conversation, connection, AUDIO))
    return False
