"""Inbound WhatsApp Cloud API payload handling."""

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
