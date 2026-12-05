import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny

from apps.identity.api.throttles import ClientRateThrottle
from apps.whatsapp.models import WebhookEvent, WhatsAppConnection
from apps.whatsapp.services.inbound import split_payload
from apps.whatsapp.tasks import process_webhook_event

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 1_048_576


class WebhookThrottle(ClientRateThrottle):
    scope = "whatsapp_webhook"

    def allow_request(self, request, view):
        # Fail open: with the cache (Redis) down, a received message must still be stored.
        try:
            return super().allow_request(request, view)
        except Exception as exc:
            # Only the class: the exception text may carry the cache URL and credentials.
            logger.warning("WhatsApp webhook throttle unavailable (%s); allowing request",
                           type(exc).__name__)
            return True


def _verify(request):
    expected = request.GET.get("hub.verify_token", "")
    if request.GET.get("hub.mode") == "subscribe" and hmac.compare_digest(
            expected.encode(), settings.WHATSAPP_VERIFY_TOKEN.encode()):
        return HttpResponse(request.GET.get("hub.challenge", ""), content_type="text/plain")
    return HttpResponse(status=403)


def _read_body(request):
    """Raw body, or None when it exceeds the limit. Never touches DRF parsers."""
    try:
        declared = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        declared = 0
    if declared > MAX_BODY_BYTES:
        return None
    try:
        body = request.body
    except RequestDataTooBig:
        return None
    return None if len(body) > MAX_BODY_BYTES else body


def _signature_ok(body: bytes, header: str) -> bool:
    digest = hmac.new(settings.WHATSAPP_APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header.encode(), f"sha256={digest}".encode())


def _dispatch(event_id):
    # The row is already committed. If the broker is down we still answer 200; the event stays
    # "received" and requeue_stale (tasks.py) reschedules it, so it is not lost.
    try:
        process_webhook_event.delay(event_id)
    except Exception as exc:
        # No traceback: it may carry the broker URL and its credentials.
        logger.warning("Could not schedule webhook event id=%s (%s)", event_id,
                       type(exc).__name__)


def _store(items):
    created_ids = []
    restaurants = {}
    with transaction.atomic():
        for item in items:
            pnid = item["phone_number_id"]
            if pnid not in restaurants:
                restaurants[pnid] = WhatsAppConnection.objects.filter(
                    phone_number_id=pnid).values_list("restaurant_id", flat=True).first()
            restaurant_id = restaurants[pnid]
            event, created = WebhookEvent.objects.get_or_create(
                event_key=item["event_key"],
                defaults={
                    "phone_number_id": pnid,
                    "payload": item["payload"],
                    "restaurant_id": restaurant_id,
                    "status": (WebhookEvent.Status.RECEIVED if restaurant_id
                               else WebhookEvent.Status.IGNORED),
                },
            )
            if created and restaurant_id is None:
                logger.warning("WhatsApp webhook for unknown phone_number_id=%s", pnid)
            elif created:
                created_ids.append(event.id)
        for event_id in created_ids:
            transaction.on_commit(lambda event_id=event_id: _dispatch(event_id))


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([WebhookThrottle])
def webhook_view(request):
    if request.method == "GET":
        return _verify(request)
    body = _read_body(request)
    if body is None:
        return JsonResponse({"detail": "Corpo grande demais."}, status=413)
    if not _signature_ok(body, request.META.get("HTTP_X_HUB_SIGNATURE_256", "")):
        return JsonResponse({"detail": "Assinatura inválida."}, status=403)
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        payload = None
    if not isinstance(payload, dict):
        return JsonResponse({"detail": "JSON inválido."}, status=400)
    items = split_payload(payload)
    _store(items)
    return JsonResponse({"received": len(items)})
