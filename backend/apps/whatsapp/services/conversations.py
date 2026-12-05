import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.identity.models import User
from apps.whatsapp.models import Conversation, ConversationEvent, Message
from apps.whatsapp.services import outbound

logger = logging.getLogger(__name__)

S = Conversation.Status
Kind = ConversationEvent.Kind

REASON_NO_AUTOMATION = "Sem resposta automática disponível"
REASONS_BY_KIND = {
    "audio": "Áudio recebido",
    "image": "Imagem recebida",
    "document": "Documento recebido",
    "location": "Localização recebida",
    "sticker": "Figurinha recebida",
    "other": "Mensagem não suportada",
}
STATE_CHANGED = "Esta conversa mudou de estado. Atualize a página."
MANAGERS = (User.Role.ADMIN, User.Role.MANAGER)
MAX_REPLY_LENGTH = 4096
REPLY_NOT_ASSIGNED = "Assuma a conversa para responder."
REPLY_OTHER_ASSIGNEE = "Outra pessoa está atendendo esta conversa."
REPLY_BLANK = "Escreva uma mensagem."
REPLY_TOO_LONG = f"A mensagem pode ter no máximo {MAX_REPLY_LENGTH} caracteres."
REPLY_OUTSIDE_WINDOW = ("Fora da janela de 24h do WhatsApp: só é possível responder depois que "
                        "o cliente mandar uma nova mensagem.")

ALERT_OWNER_AFTER = timedelta(minutes=30)
ALERT_ALL_AFTER = timedelta(minutes=60)
AUTO_RETURN_AFTER = timedelta(hours=2)
ALERT_REASONS = {1: "30 min sem atividade", 2: "60 min sem atividade"}


class ReplyRejected(ValueError):
    """The reply text or timing is invalid (blank, too long, outside the 24h window)."""


class ConversationConflict(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def _record(conversation, kind, actor, from_status, to_status, reason="", reason_code=""):
    ConversationEvent.objects.create(
        restaurant=conversation.restaurant, conversation=conversation, actor=actor,
        kind=kind, from_status=from_status, to_status=to_status, reason=reason)
    metadata = {"from_status": from_status, "to_status": to_status}
    if reason_code:
        metadata["reason_code"] = reason_code
    record_event(actor=actor, tenant=conversation.restaurant, action=f"conversation.{kind}",
                 target_type="conversation", target_id=conversation.pk, metadata=metadata)


def _locked(conversation_id, user) -> Conversation:
    """Lock the conversation row; 404-equivalent when it is not the user's restaurant."""
    return (Conversation.objects.select_for_update()
            .get(pk=conversation_id, restaurant_id=user.restaurant_id))


def _is_manager(user) -> bool:
    return user.role in MANAGERS


def _owns(conversation, user) -> bool:
    return conversation.status == S.HUMAN and conversation.assigned_to_id == user.pk


def _can_transfer(conversation, user) -> bool:
    return _is_manager(user) and conversation.status == S.HUMAN and not _owns(conversation, user)


def _can_leave(conversation, user, kind) -> bool:
    """Close/return rules: the owner or a manager leaves `human`; only a manager returns
    a conversation that is still waiting."""
    if conversation.status == S.HUMAN:
        return _is_manager(user) or _owns(conversation, user)
    return conversation.status == S.WAITING_HUMAN and kind == Kind.RETURNED and _is_manager(user)


def permissions_for(conversation, user) -> dict:
    """What `user` may do with `conversation` right now; uses the same predicates as the actions."""
    return {
        "assume": conversation.status != S.HUMAN,
        "transfer": _can_transfer(conversation, user),
        "close": _can_leave(conversation, user, Kind.CLOSED),
        "return": _can_leave(conversation, user, Kind.RETURNED),
        "reply": _owns(conversation, user),
    }


def route_inbound(conversation, message) -> bool:
    """Decide what to do with an inbound message. Returns True if the state changed.

    Assistant not active: every message that reaches an automation/closed conversation goes
    to a human (E4). Active: see `_route_assistant`.
    """
    from apps.assistant.availability import assistant_active

    if assistant_active(conversation.restaurant):
        return _route_assistant(conversation, message)
    reason = REASONS_BY_KIND.get(message.kind, REASON_NO_AUTOMATION)
    origin = [S.AUTOMATION, S.CLOSED]
    previous = conversation.status
    with transaction.atomic():
        changed = Conversation.objects.filter(pk=conversation.pk, status__in=origin).update(
            status=S.WAITING_HUMAN, handoff_reason=reason, waiting_since=timezone.now(),
            alert_level=0, assigned_to=None)
        if not changed:
            return False
        conversation.refresh_from_db()
        _record(conversation, Kind.HANDOFF, None, previous, S.WAITING_HUMAN, reason=reason,
                reason_code=message.kind)
    return True


def _after_commit(function, *args):
    transaction.on_commit(lambda: function(*args))


def _route_assistant(conversation, message) -> bool:
    from apps.assistant import services

    changed = False
    with transaction.atomic():
        if Conversation.objects.filter(pk=conversation.pk, status=S.CLOSED).update(
                status=S.AUTOMATION, assigned_to=None, alert_level=0, waiting_since=None,
                handoff_reason=""):
            conversation.refresh_from_db()
            _record(conversation, Kind.REOPENED, None, S.CLOSED, S.AUTOMATION)
            changed = True
        status = Conversation.objects.values_list("status", flat=True).get(pk=conversation.pk)
        if status == S.AUTOMATION:
            if message.kind == Message.Kind.TEXT:
                _after_commit(services.schedule_answer, conversation.pk, message.pk)
            elif message.kind == Message.Kind.AUDIO:
                _after_commit(services.schedule_transcription, message.pk)
        elif message.kind == Message.Kind.AUDIO:
            _after_commit(services.schedule_transcription, message.pk)
    if status != S.AUTOMATION or message.kind in (Message.Kind.TEXT, Message.Kind.AUDIO):
        return changed
    if message.kind == Message.Kind.OTHER:
        reason = "Sem resposta na base"
    else:
        reason = REASONS_BY_KIND[message.kind]
    from apps.whatsapp.models import WhatsAppConnection

    conversation.refresh_from_db()
    connection = WhatsAppConnection.objects.filter(restaurant=conversation.restaurant).first()
    notice = services.media_notice(conversation, connection, message.kind)
    return hand_off(conversation.pk, reason, notice) or changed


def _answer_pending(conversation) -> None:
    """After a return to automation: answer the customer's last message if it is still open.
    Only text, or audio already transcribed; other kinds were seen by staff and the next
    message routes normally.
    Call inside the transaction; the task is queued after the commit."""
    from apps.assistant import services
    from apps.assistant.availability import assistant_active

    if not assistant_active(conversation.restaurant):
        return
    last = Message.objects.filter(conversation_id=conversation.pk).order_by("-id").first()
    answerable = last is not None and (
        last.kind == Message.Kind.TEXT
        or (last.kind == Message.Kind.AUDIO and (last.transcript or "").strip()))
    if (not answerable or last.direction != Message.Direction.INBOUND
            or conversation.last_inbound_at is None
            or timezone.now() - conversation.last_inbound_at > outbound.WINDOW):
        return
    _after_commit(services.schedule_answer, conversation.pk, last.pk)


def assume(conversation_id, user) -> Conversation:
    with transaction.atomic():
        conversation = _locked(conversation_id, user)
        previous = conversation.status
        if previous == S.HUMAN:
            if conversation.assigned_to_id == user.pk:
                raise ConversationConflict("Você já está atendendo esta conversa.")
            raise ConversationConflict("Outra pessoa já assumiu esta conversa.")
        now = timezone.now()
        changed = Conversation.objects.filter(
            pk=conversation.pk, status__in=[S.AUTOMATION, S.WAITING_HUMAN, S.CLOSED]
        ).update(status=S.HUMAN, assigned_to=user, assigned_at=now,
                 last_human_activity_at=now, alert_level=0)
        if not changed:
            raise ConversationConflict(STATE_CHANGED)
        conversation.refresh_from_db()
        _record(conversation, Kind.ASSIGNED, user, previous, S.HUMAN)
    return conversation


def transfer(conversation_id, user) -> Conversation:
    with transaction.atomic():
        conversation = _locked(conversation_id, user)
        if not _is_manager(user):
            raise PermissionError("Só administrador ou gerente pode transferir.")
        if conversation.status != S.HUMAN:
            raise ConversationConflict(STATE_CHANGED)
        if not _can_transfer(conversation, user):
            raise ConversationConflict("Você já está atendendo esta conversa.")
        now = timezone.now()
        changed = Conversation.objects.filter(
            pk=conversation.pk, status=S.HUMAN, assigned_to_id=conversation.assigned_to_id
        ).update(assigned_to=user, assigned_at=now, last_human_activity_at=now, alert_level=0)
        if not changed:
            raise ConversationConflict(STATE_CHANGED)
        conversation.refresh_from_db()
        _record(conversation, Kind.TRANSFERRED, user, S.HUMAN, S.HUMAN)
    return conversation


def _leave_human(conversation_id, user, kind, new_status, extra) -> Conversation:
    with transaction.atomic():
        conversation = _locked(conversation_id, user)
        previous = conversation.status
        if previous == S.HUMAN:
            if not _can_leave(conversation, user, kind):
                raise PermissionError("Só o responsável, administrador ou gerente pode fazer isso.")
            origin = [S.HUMAN]
        elif previous == S.WAITING_HUMAN and kind == Kind.RETURNED:
            if not _can_leave(conversation, user, kind):
                raise PermissionError("Só administrador ou gerente pode devolver esta conversa.")
            origin = [S.WAITING_HUMAN]
        else:
            raise ConversationConflict(STATE_CHANGED)
        changed = Conversation.objects.filter(pk=conversation.pk, status__in=origin).update(
            status=new_status, **extra)
        if not changed:
            raise ConversationConflict(STATE_CHANGED)
        conversation.refresh_from_db()
        _record(conversation, kind, user, previous, new_status)
        if kind == Kind.RETURNED:
            _answer_pending(conversation)
    return conversation


def close(conversation_id, user) -> Conversation:
    return _leave_human(conversation_id, user, Kind.CLOSED, S.CLOSED,
                        {"assigned_to": None, "alert_level": 0})


def return_to_automation(conversation_id, user) -> Conversation:
    return _leave_human(conversation_id, user, Kind.RETURNED, S.AUTOMATION,
                        {"assigned_to": None, "alert_level": 0, "waiting_since": None,
                         "handoff_reason": ""})


def queue_human_reply(conversation_id, user, text) -> Message:
    """Queue a reply written by the person handling the conversation.

    Counts as human activity: refreshes last_human_activity_at and clears the alert level.
    The audit entry carries only ids, never the text.
    """
    with transaction.atomic():
        conversation = _locked(conversation_id, user)
        if conversation.status != S.HUMAN:
            raise ConversationConflict(REPLY_NOT_ASSIGNED)
        if conversation.assigned_to_id != user.pk:
            raise ConversationConflict(REPLY_OTHER_ASSIGNEE)
        text = (text or "").strip()
        if not text:
            raise ReplyRejected(REPLY_BLANK)
        if len(text) > MAX_REPLY_LENGTH:
            raise ReplyRejected(REPLY_TOO_LONG)
        last_inbound = conversation.last_inbound_at
        if last_inbound is None or timezone.now() - last_inbound > outbound.WINDOW:
            raise ReplyRejected(REPLY_OUTSIDE_WINDOW)
        message = outbound.queue_text(conversation, text, sent_by=user)
        Conversation.objects.filter(pk=conversation.pk).update(
            last_human_activity_at=timezone.now(), alert_level=0)
        record_event(actor=user, tenant=conversation.restaurant, action="conversation.replied",
                     target_type="conversation", target_id=conversation.pk)
    return message


def auto_return(conversation_id, seen_activity) -> bool:
    """Give an idle conversation back to automation. Returns True if it did.

    Conditional on the activity value the sweep read: a reply, assumption or transfer that
    lands in between changes last_human_activity_at, and then nothing is returned (the reply
    wins). If the return wins, the late reply gets ConversationConflict(REPLY_NOT_ASSIGNED).
    """
    with transaction.atomic():
        changed = Conversation.objects.filter(
            pk=conversation_id, status=S.HUMAN, last_human_activity_at=seen_activity,
        ).update(status=S.AUTOMATION, assigned_to=None, alert_level=0, waiting_since=None,
                 handoff_reason="")
        if not changed:
            return False
        conversation = Conversation.objects.get(pk=conversation_id)
        _record(conversation, Kind.AUTO_RETURNED, None, S.HUMAN, S.AUTOMATION)
        _answer_pending(conversation)
    return True


def raise_alert(conversation_id, seen_activity, level) -> bool:
    """Raise the alert level of an idle conversation, conditional like auto_return."""
    with transaction.atomic():
        changed = Conversation.objects.filter(
            pk=conversation_id, status=S.HUMAN, last_human_activity_at=seen_activity,
            alert_level__lt=level,
        ).update(alert_level=level)
        if not changed:
            return False
        conversation = Conversation.objects.get(pk=conversation_id)
        _record(conversation, Kind.ALERT, None, S.HUMAN, S.HUMAN, reason=ALERT_REASONS[level])
    return True


def sweep_inactive(now=None) -> dict:
    """Alert on and return conversations without human activity. Runs every 60 s (beat)."""
    now = now or timezone.now()
    alerted = returned = 0
    idle = (Conversation.objects
            .filter(status=S.HUMAN, last_human_activity_at__lte=now - ALERT_OWNER_AFTER)
            .order_by("id").values_list("pk", "last_human_activity_at", "alert_level"))
    for pk, seen, level in idle.iterator():
        inactive_for = now - seen
        try:
            if inactive_for >= AUTO_RETURN_AFTER:
                returned += auto_return(pk, seen)
            elif inactive_for >= ALERT_ALL_AFTER and level < 2:
                alerted += raise_alert(pk, seen, 2)
            elif inactive_for < ALERT_ALL_AFTER and level < 1:
                alerted += raise_alert(pk, seen, 1)
        except Exception:
            logger.exception("Sweep failed for conversation id=%s", pk)
    return {"alerted": alerted, "returned": returned}


def hand_off(conversation_id: int, reason: str, notice: str) -> bool:
    """Automation gives up: move to the queue and tell the customer. False if not in automation."""
    with transaction.atomic():
        changed = Conversation.objects.filter(pk=conversation_id, status=S.AUTOMATION).update(
            status=S.WAITING_HUMAN, handoff_reason=reason, waiting_since=timezone.now(),
            alert_level=0, assigned_to=None)
        if not changed:
            return False
        conversation = Conversation.objects.select_related("restaurant").get(pk=conversation_id)
        _record(conversation, Kind.HANDOFF, None, S.AUTOMATION, S.WAITING_HUMAN, reason=reason,
                reason_code=reason)
        outbound.queue_text(conversation, notice)
    return True


def deliver_assistant_reply(conversation_id: int, text: str,
                            trigger_message_id: int) -> Message | None:
    """Queue the automatic answer only if the conversation is still in automation and no
    newer inbound message arrived (that message's own run answers instead)."""
    with transaction.atomic():
        # Lock only the conversation row (never the restaurant): of=("self",).
        conversation = (Conversation.objects.select_for_update(of=("self",))
                        .filter(pk=conversation_id).first())
        if conversation is None or conversation.status != S.AUTOMATION:
            return None
        if Message.objects.filter(conversation_id=conversation_id,
                                  direction=Message.Direction.INBOUND,
                                  pk__gt=trigger_message_id).exists():
            return None
        return outbound.queue_text(conversation, text)
