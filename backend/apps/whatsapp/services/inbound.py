"""Inbound WhatsApp Cloud API payload handling."""
from datetime import UTC, datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.whatsapp.models import (
    Conversation,
    Customer,
    Message,
    WebhookEvent,
    WhatsAppConnection,
)
from apps.whatsapp.services import connection as connection_service
from apps.whatsapp.services import conversations, outbound

MAX_EVENT_KEY_LENGTH = 255
MAX_PHONE_NUMBER_ID_LENGTH = 64


def _dicts(items):
    return [item for item in items or [] if isinstance(item, dict)]


def split_payload(payload: dict) -> list[dict]:
    """One item per message and one per status found in ``entry[].changes[].value``."""
    items = []
    for entry in _dicts(payload.get("entry")):
        for change in _dicts(entry.get("changes")):
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            metadata = value.get("metadata")
            phone_number_id = (metadata.get("phone_number_id")
                               if isinstance(metadata, dict) else None)
            if (not isinstance(phone_number_id, str) or not phone_number_id
                    or len(phone_number_id) > MAX_PHONE_NUMBER_ID_LENGTH):
                continue
            contacts = _dicts(value.get("contacts"))
            for message in _dicts(value.get("messages")):
                wamid = message.get("id")
                if not wamid or not isinstance(wamid, str):
                    continue
                contact = next(
                    (c for c in contacts if c.get("wa_id") == message.get("from")), {})
                items.append({"event_key": f"msg:{wamid}", "phone_number_id": phone_number_id,
                              "payload": {"message": message, "contact": contact}})
            for status in _dicts(value.get("statuses")):
                wamid, state = status.get("id"), status.get("status")
                if not wamid or not state or not isinstance(wamid, str) \
                        or not isinstance(state, str):
                    continue
                items.append({"event_key": f"status:{wamid}:{state}",
                              "phone_number_id": phone_number_id,
                              "payload": {"status": status}})
    return [i for i in items if len(i["event_key"]) <= MAX_EVENT_KEY_LENGTH]


# ---------------------------------------------------------------------------
# Processing of stored events
# ---------------------------------------------------------------------------

KIND_MAP = {
    "text": Message.Kind.TEXT,
    "audio": Message.Kind.AUDIO,
    "voice": Message.Kind.AUDIO,
    "image": Message.Kind.IMAGE,
    "document": Message.Kind.DOCUMENT,
    "location": Message.Kind.LOCATION,
    "sticker": Message.Kind.STICKER,
}
MEDIA_KINDS = {"audio", "voice", "image", "document", "sticker"}
STATUS_ORDER = {
    Message.Status.PENDING: 0,
    Message.Status.SENT: 1,
    Message.Status.DELIVERED: 2,
    Message.Status.READ: 3,
}
DEFAULT_FAILURE_REASON = "Falha informada pela Meta."


def process_event(event: WebhookEvent) -> None:
    with transaction.atomic():
        event = WebhookEvent.objects.select_for_update().filter(pk=event.pk).first()
        if event is None or event.status in (WebhookEvent.Status.PROCESSED,
                                             WebhookEvent.Status.IGNORED):
            return
        payload = event.payload if isinstance(event.payload, dict) else {}
        if event.restaurant_id is not None:
            if isinstance(payload.get("message"), dict):
                _process_message(event.restaurant, payload["message"],
                                 payload.get("contact") or {})
            elif isinstance(payload.get("status"), dict):
                _process_status(event.restaurant, payload["status"])
        event.status = WebhookEvent.Status.PROCESSED
        event.processed_at = timezone.now()
        event.save(update_fields=["status", "processed_at"])


def _timestamp(value) -> datetime:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return timezone.now()


def _profile_name(contact) -> str:
    profile = contact.get("profile") if isinstance(contact, dict) else None
    name = profile.get("name") if isinstance(profile, dict) else None
    return name[:120] if isinstance(name, str) else ""


def _process_message(restaurant, message: dict, contact: dict) -> None:
    wamid = message.get("id")
    wa_id = message.get("from")
    if not isinstance(wa_id, str) or not wa_id or len(wa_id) > 32 or len(wamid) > 128:
        return
    if Message.objects.filter(provider_message_id=wamid).exists():
        return

    name = _profile_name(contact)
    customer, created = Customer.objects.get_or_create(
        restaurant=restaurant, wa_id=wa_id, defaults={"profile_name": name})
    # Serialises concurrent messages of the same customer (conversation and window updates).
    customer = Customer.objects.select_for_update().get(pk=customer.pk)
    if name and customer.profile_name != name:
        customer.profile_name = name
        customer.save(update_fields=["profile_name"])

    conversation = (Conversation.objects.filter(restaurant=restaurant, customer=customer)
                    .order_by("-created_at", "-id").first())
    if conversation is None:
        conversation = Conversation.objects.create(restaurant=restaurant, customer=customer)

    msg_type = message.get("type")
    kind = KIND_MAP.get(msg_type, Message.Kind.OTHER)
    body = message.get(msg_type) if isinstance(msg_type, str) else None
    body = body if isinstance(body, dict) else {}
    text = body.get("body") if kind == Message.Kind.TEXT else ""
    media_id = body.get("id") if msg_type in MEDIA_KINDS else ""
    inbound_message = Message.objects.create(
        restaurant=restaurant, conversation=conversation,
        direction=Message.Direction.INBOUND, kind=kind,
        text=text if isinstance(text, str) else "",
        media_id=media_id[:128] if isinstance(media_id, str) else "",
        provider_message_id=wamid, status=Message.Status.RECEIVED,
    )

    received_at = _timestamp(message.get("timestamp"))
    if conversation.last_inbound_at is None or received_at > conversation.last_inbound_at:
        conversation.last_inbound_at = received_at
        conversation.save(update_fields=["last_inbound_at"])

    # Route: hand-off to the human queue (E4) or to the assistant when it is active. The E3
    # welcome below is skipped when the assistant is active (its first message introduces it).
    conversations.route_inbound(conversation, inbound_message)

    connection = WhatsAppConnection.objects.filter(restaurant=restaurant).first()
    if connection is None:
        return
    # Ruling R1: only a `connecting` connection is activated by an inbound message.
    if connection.status == WhatsAppConnection.Status.CONNECTING \
            and connection_service.mark_active(connection):
        outbound.flush_pending(connection)
        record_event(actor=None, tenant=restaurant, action="whatsapp.activated",
                     target_type="whatsapp_connection", target_id=connection.pk)

    from apps.assistant.availability import assistant_active

    if created and connection.welcome_message.strip() and not assistant_active(restaurant):
        try:
            with transaction.atomic():
                outbound.queue_text(conversation, connection.welcome_message, is_welcome=True)
        except IntegrityError:
            pass  # another first message already queued the welcome


def _process_status(restaurant, status: dict) -> None:
    message = (Message.objects.select_for_update()
               .filter(restaurant=restaurant, provider_message_id=status.get("id")).first())
    if message is None:
        return
    new = status.get("status")
    if new == Message.Status.FAILED:
        if message.status in (Message.Status.READ, Message.Status.FAILED):
            return
        errors = status.get("errors")
        first = errors[0] if isinstance(errors, list) and errors else None
        title = first.get("title") if isinstance(first, dict) else None
        message.status = Message.Status.FAILED
        message.failure_reason = (title if isinstance(title, str) and title
                                  else DEFAULT_FAILURE_REASON)[:200]
        message.save(update_fields=["status", "failure_reason"])
        return
    current_rank = STATUS_ORDER.get(message.status)
    new_rank = STATUS_ORDER.get(new)
    if current_rank is None or new_rank is None or new_rank <= current_rank:
        return
    message.status = new
    message.save(update_fields=["status"])
