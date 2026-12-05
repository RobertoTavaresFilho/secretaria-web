from celery import shared_task

from apps.whatsapp.services import outbound


@shared_task(bind=True, max_retries=outbound.MAX_RETRIES)
def send_message(self, message_id: int):
    exhausted = self.request.retries >= self.max_retries
    if outbound.deliver(message_id, exhausted=exhausted):
        raise self.retry(countdown=outbound.backoff(self.request.retries))


@shared_task
def process_webhook_event(event_id: int):
    """Processes one stored WebhookEvent. Implemented in Task 5."""
