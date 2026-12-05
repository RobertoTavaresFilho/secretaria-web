import hashlib
import hmac
import json

from django.conf import settings


def sign(body: bytes, secret: str | None = None) -> str:
    secret = settings.WHATSAPP_APP_SECRET if secret is None else secret
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def signed_post(client, payload, secret=None, url="/api/whatsapp/webhook/"):
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return client.post(url, data=body, content_type="application/json",
                       HTTP_X_HUB_SIGNATURE_256=sign(body, secret))


def text_message(wamid, wa_id="5511999990001", body="oi", timestamp="1733400000"):
    return {"id": wamid, "from": wa_id, "timestamp": timestamp, "type": "text",
            "text": {"body": body}}


def cloud_payload(phone_number_id="PNID1", messages=(), statuses=(), names=None):
    names = names or {}
    value = {
        "messaging_product": "whatsapp",
        "metadata": {"display_phone_number": "551130000000", "phone_number_id": phone_number_id},
    }
    if messages:
        value["contacts"] = [
            {"wa_id": m["from"], "profile": {"name": names.get(m["from"], "Cliente")}}
            for m in messages
        ]
        value["messages"] = list(messages)
    if statuses:
        value["statuses"] = list(statuses)
    return {"object": "whatsapp_business_account",
            "entry": [{"id": "WABA1", "changes": [{"field": "messages", "value": value}]}]}


def status_item(wamid, status="delivered", recipient="5511999990001"):
    return {"id": wamid, "status": status, "timestamp": "1733400100", "recipient_id": recipient}


def sample_payload(phone_number_id="PNID1"):
    return cloud_payload(
        phone_number_id,
        messages=[text_message("wamid.A"), text_message("wamid.B", wa_id="5511999990002")],
        statuses=[status_item("wamid.OUT1")],
    )
