from celery import shared_task

from apps.assistant import services


@shared_task(acks_late=True)
def answer_conversation(conversation_id: int, trigger_message_id: int):
    """No automatic retry: failures hand the conversation to a person."""
    services.run_assistant(conversation_id, trigger_message_id)
