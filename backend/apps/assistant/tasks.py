from celery import shared_task

from apps.assistant import services


@shared_task(acks_late=True, soft_time_limit=90, time_limit=120)
def answer_conversation(conversation_id: int, trigger_message_id: int):
    """No automatic retry: failures hand the conversation to a person."""
    services.run_assistant(conversation_id, trigger_message_id)


@shared_task(acks_late=True, time_limit=150, soft_time_limit=120)
def transcribe_message(message_id: int):
    """Own queue (heavy CPU). No automatic retry: failures hand the conversation over."""
    services.transcribe(message_id)
