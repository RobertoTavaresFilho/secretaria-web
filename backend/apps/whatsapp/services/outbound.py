import logging
import random
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.whatsapp import graph
from apps.whatsapp.graph import GraphError
from apps.whatsapp.models import Conversation, Message, WhatsAppConnection
from apps.whatsapp.services import connection as connection_service

logger = logging.getLogger(__name__)

WINDOW = timedelta(hours=24)
MAX_RETRIES = 6
BACKOFF_BASE_SECONDS = 10
TEMPORARY_REASON = "Falha temporária persistente na Meta."
CREDENTIAL_REASON = "Token inválido ou revogado na Meta."
TOKEN_UNREADABLE_REASON = "Não foi possível ler o token salvo. Peça a reconexão do número."


def backoff(retries: int) -> float:
    """Exponential delay starting at 10 s, plus up to 25% jitter."""
    base = BACKOFF_BASE_SECONDS * 2 ** retries
    return base + random.uniform(0, base * 0.25)


def _dispatch(message_id: int) -> None:
    """Schedule the send. Runs in on_commit callbacks, so it must never raise.

    If the broker is down the message stays pending and requeue_stale (tasks.py) picks it up.
    """
    from apps.whatsapp.tasks import send_message

    try:
        send_message.delay(message_id)
    except Exception as exc:
        # Only the id and the class: the text may carry the broker URL or message content.
        logger.warning("Could not schedule WhatsApp message id=%s (%s)", message_id,
                       type(exc).__name__)


def queue_text(conversation, text: str, *, is_welcome: bool = False, sent_by=None) -> Message:
    """Queue an outbound text. `sent_by` is the person who wrote it; None means automatic."""
    message = Message.objects.create(
        restaurant=conversation.restaurant, conversation=conversation,
        direction=Message.Direction.OUTBOUND, kind=Message.Kind.TEXT, text=text,
        status=Message.Status.PENDING, is_welcome=is_welcome, sent_by=sent_by,
    )
    transaction.on_commit(lambda: _dispatch(message.id))
    return message


def flush_pending(connection) -> int:
    """Schedule every pending outbound message of the restaurant, after the commit.

    Dispatching on commit matters: callers activate the connection in the same transaction,
    and a worker must not read the connection before that change is visible.
    """
    ids = list(Message.objects.filter(
        restaurant=connection.restaurant, direction=Message.Direction.OUTBOUND,
        status=Message.Status.PENDING,
    ).order_by("id").values_list("id", flat=True))
    for message_id in ids:
        transaction.on_commit(lambda message_id=message_id: _dispatch(message_id))
    return len(ids)


def deliver(message_id: int, *, exhausted: bool = False) -> bool:
    """Try to send one message. Returns True when a temporary error asks for a retry.

    `exhausted` means no retries are left: a temporary error then fails the message.
    """
    with transaction.atomic():
        # Lock order: message, then conversation (transitions lock only the conversation).
        # Rule: nothing may lock a conversation and then an existing message (deadlock).
        # of=("self",) keeps the joined conversation/customer rows out of the first lock.
        message = (Message.objects.select_for_update(of=("self",))
                   .select_related("conversation__customer").filter(pk=message_id).first())
        if message is None or message.status != Message.Status.PENDING:
            return False
        conversation = Conversation.objects.select_for_update().get(pk=message.conversation_id)
        if message.sent_by_id is None and conversation.status == Conversation.Status.HUMAN:
            # Exclusion: automation never speaks while a person is handling the conversation.
            message.status = Message.Status.CANCELLED
            message.save(update_fields=["status"])
            return False
        connection = WhatsAppConnection.objects.filter(restaurant_id=message.restaurant_id).first()
        if connection is None or connection.status != WhatsAppConnection.Status.ACTIVE:
            return False
        last_inbound = conversation.last_inbound_at
        if last_inbound is None or timezone.now() - last_inbound > WINDOW:
            message.status = Message.Status.NOT_SENT_WINDOW
            message.save(update_fields=["status"])
            return False

        try:
            client = graph.get_graph_client(connection)
        except ValueError:
            # The stored token cannot be decrypted (key lost or rotated away). Retrying will
            # not help: fail the connection so the team reconnects; the message stays pending.
            connection_service.mark_failed(connection, TOKEN_UNREADABLE_REASON)
            return False
        try:
            wamid = client.send_text(message.conversation.customer.wa_id, message.text)
        except GraphError as exc:
            return _handle_error(message, connection, exc, exhausted)
        finally:
            client.close()
        # Accepted risk: if this save fails after Meta accepted the message, it stays
        # `pending` and a later retry may send a duplicate. We prefer that to losing it.
        message.status = Message.Status.SENT
        message.provider_message_id = wamid
        message.sent_at = timezone.now()
        message.save(update_fields=["status", "provider_message_id", "sent_at"])
        return False


def _handle_error(message, connection, exc: GraphError, exhausted: bool) -> bool:
    if exc.kind == "temporary":
        message.attempts += 1
        if exhausted:
            message.status = Message.Status.FAILED
            message.failure_reason = TEMPORARY_REASON
            message.save(update_fields=["attempts", "status", "failure_reason"])
            return False
        message.save(update_fields=["attempts"])
        return True
    if exc.kind == "credential":
        # The message stays pending; it is flushed once the connection is re-established.
        connection_service.mark_failed(connection, CREDENTIAL_REASON)
        return False
    message.status = Message.Status.FAILED
    message.failure_reason = (exc.detail or "Mensagem recusada pela Meta.")[:200]
    message.save(update_fields=["status", "failure_reason"])
    return False
