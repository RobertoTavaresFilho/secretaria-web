import logging
import random
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.whatsapp import graph
from apps.whatsapp.graph import GraphError
from apps.whatsapp.models import Message, WhatsAppConnection
from apps.whatsapp.services import connection as connection_service

logger = logging.getLogger(__name__)

WINDOW = timedelta(hours=24)
MAX_RETRIES = 6
BACKOFF_BASE_SECONDS = 10
TEMPORARY_REASON = "Falha temporária persistente na Meta."
CREDENTIAL_REASON = "Token inválido ou revogado na Meta."


def backoff(retries: int) -> float:
    """Exponential delay starting at 10 s, plus up to 25% jitter."""
    base = BACKOFF_BASE_SECONDS * 2 ** retries
    return base + random.uniform(0, base * 0.25)


def queue_text(conversation, text: str, *, is_welcome: bool = False) -> Message:
    from apps.whatsapp.tasks import send_message

    message = Message.objects.create(
        restaurant=conversation.restaurant, conversation=conversation,
        direction=Message.Direction.OUTBOUND, kind=Message.Kind.TEXT, text=text,
        status=Message.Status.PENDING, is_welcome=is_welcome,
    )
    transaction.on_commit(lambda: send_message.delay(message.id))
    return message


def flush_pending(connection) -> int:
    """Schedule every pending outbound message of the restaurant, after the commit.

    Dispatching on commit matters: callers activate the connection in the same transaction,
    and a worker must not read the connection before that change is visible.
    """
    from apps.whatsapp.tasks import send_message

    ids = list(Message.objects.filter(
        restaurant=connection.restaurant, direction=Message.Direction.OUTBOUND,
        status=Message.Status.PENDING,
    ).order_by("id").values_list("id", flat=True))
    for message_id in ids:
        transaction.on_commit(lambda message_id=message_id: send_message.delay(message_id))
    return len(ids)


def deliver(message_id: int, *, exhausted: bool = False) -> bool:
    """Try to send one message. Returns True when a temporary error asks for a retry.

    `exhausted` means no retries are left: a temporary error then fails the message.
    """
    with transaction.atomic():
        message = (Message.objects.select_for_update()
                   .select_related("conversation__customer").filter(pk=message_id).first())
        if message is None or message.status != Message.Status.PENDING:
            return False
        connection = WhatsAppConnection.objects.filter(restaurant_id=message.restaurant_id).first()
        if connection is None or connection.status != WhatsAppConnection.Status.ACTIVE:
            return False
        last_inbound = message.conversation.last_inbound_at
        if last_inbound is None or timezone.now() - last_inbound > WINDOW:
            message.status = Message.Status.NOT_SENT_WINDOW
            message.save(update_fields=["status"])
            return False

        client = graph.get_graph_client(connection)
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
