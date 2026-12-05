import logging
from datetime import timedelta

from celery import shared_task
from django.db.models import F
from django.utils import timezone

from apps.whatsapp.models import Message, WebhookEvent, WhatsAppConnection
from apps.whatsapp.services import conversations, inbound, outbound

logger = logging.getLogger(__name__)

EVENT_MAX_RETRIES = 5
EVENT_BACKOFF_BASE_SECONDS = 5
STALE_AFTER = timedelta(minutes=2)
REQUEUE_BATCH = 500


def event_backoff(retries: int) -> int:
    """Exponential delay starting at 5 s."""
    return EVENT_BACKOFF_BASE_SECONDS * 2 ** retries


@shared_task(bind=True, max_retries=outbound.MAX_RETRIES)
def send_message(self, message_id: int):
    exhausted = self.request.retries >= self.max_retries
    if outbound.deliver(message_id, exhausted=exhausted):
        raise self.retry(countdown=outbound.backoff(self.request.retries))


@shared_task(bind=True, max_retries=EVENT_MAX_RETRIES)
def process_webhook_event(self, event_id: int):
    """Processes one stored WebhookEvent, retrying with backoff; failed when retries run out."""
    event = WebhookEvent.objects.filter(pk=event_id).first()
    if event is None:
        return
    try:
        inbound.process_event(event)
    except Exception as exc:
        exhausted = self.request.retries >= self.max_retries
        # Only the exception class: its text may quote message content or customer data.
        last_error = f"{type(exc).__name__}: falha ao processar o evento."[:300]
        fields = {"attempts": F("attempts") + 1, "last_error": last_error}
        if exhausted:
            fields["status"] = WebhookEvent.Status.FAILED
        # Only a still-received event: an error raised after process_event committed (e.g. by
        # an on_commit callback) must not turn a processed event into failed.
        updated = WebhookEvent.objects.filter(
            pk=event_id, status=WebhookEvent.Status.RECEIVED).update(**fields)
        if not updated:
            logger.warning("WhatsApp webhook event id=%s raised after processing (%s)",
                           event_id, type(exc).__name__)
            return
        logger.warning("WhatsApp webhook event id=%s failed (%s), retry %s/%s", event_id,
                       type(exc).__name__, self.request.retries, self.max_retries)
        if exhausted:
            return
        raise self.retry(countdown=event_backoff(self.request.retries)) from None


@shared_task
def requeue_stale() -> dict:
    """Recovery path for dispatches that never ran (broker down): runs every 60 s.

    Only items whose retry chain never started (attempts == 0) are picked. A chain that has
    started always ends in processed/failed (sent/failed for messages), and acks_late covers
    worker crashes; re-dispatching it would stack chains and break the max_retries bound.
    """
    cutoff = timezone.now() - STALE_AFTER
    event_ids = list(WebhookEvent.objects.filter(
        status=WebhookEvent.Status.RECEIVED, received_at__lt=cutoff, attempts=0,
    ).order_by("id").values_list("id", flat=True)[:REQUEUE_BATCH])
    for event_id in event_ids:
        process_webhook_event.delay(event_id)

    message_ids = list(Message.objects.filter(
        direction=Message.Direction.OUTBOUND, status=Message.Status.PENDING,
        created_at__lt=cutoff, attempts=0,
        restaurant__whatsapp_connection__status=WhatsAppConnection.Status.ACTIVE,
    ).order_by("id").values_list("id", flat=True)[:REQUEUE_BATCH])
    for message_id in message_ids:
        send_message.delay(message_id)
    return {"events": len(event_ids), "messages": len(message_ids)}


@shared_task
def sweep_conversations() -> dict:
    """Inactivity alerts (30/60 min) and automatic return (2 h): runs every 60 s."""
    return conversations.sweep_inactive()
