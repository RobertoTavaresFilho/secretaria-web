from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.identity.models import User
from apps.whatsapp.models import Conversation, ConversationEvent, Message
from apps.whatsapp.services import outbound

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
REPLY_BLANK = "Escreva uma mensagem."
REPLY_TOO_LONG = f"A mensagem pode ter no máximo {MAX_REPLY_LENGTH} caracteres."
REPLY_OUTSIDE_WINDOW = ("Fora da janela de 24h do WhatsApp: só é possível responder depois que "
                        "o cliente mandar uma nova mensagem.")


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


def route_inbound(conversation, message) -> bool:
    """Decide what to do with an inbound message. Returns True if the state changed.

    E5 REPLACEMENT POINT: this is where the AI takes over. Today there is no automatic
    answer, so every message that reaches an automation/closed conversation goes to a human.
    """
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
        if user.role not in MANAGERS:
            raise PermissionError("Só administrador ou gerente pode transferir.")
        if conversation.status != S.HUMAN:
            raise ConversationConflict(STATE_CHANGED)
        if conversation.assigned_to_id == user.pk:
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
        is_manager = user.role in MANAGERS
        if previous == S.HUMAN:
            if not (is_manager or conversation.assigned_to_id == user.pk):
                raise PermissionError("Só o responsável, administrador ou gerente pode fazer isso.")
            origin = [S.HUMAN]
        elif previous == S.WAITING_HUMAN and kind == Kind.RETURNED:
            if not is_manager:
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
        if conversation.status != S.HUMAN or conversation.assigned_to_id != user.pk:
            raise ConversationConflict(REPLY_NOT_ASSIGNED)
        text = (text or "").strip()
        if not text:
            raise ValueError(REPLY_BLANK)
        if len(text) > MAX_REPLY_LENGTH:
            raise ValueError(REPLY_TOO_LONG)
        last_inbound = conversation.last_inbound_at
        if last_inbound is None or timezone.now() - last_inbound > outbound.WINDOW:
            raise ValueError(REPLY_OUTSIDE_WINDOW)
        message = outbound.queue_text(conversation, text, sent_by=user)
        Conversation.objects.filter(pk=conversation.pk).update(
            last_human_activity_at=timezone.now(), alert_level=0)
        record_event(actor=user, tenant=conversation.restaurant, action="conversation.replied",
                     target_type="conversation", target_id=conversation.pk)
    return message
