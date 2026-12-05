from django.db.models import F, OuterRef, Subquery
from django.utils import timezone
from rest_framework import status as http
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.tenants.permissions import RestaurantMember
from apps.whatsapp.api.panel import MAX_PAGE, PAGE_SIZE, _message_payload
from apps.whatsapp.models import Conversation, Message
from apps.whatsapp.services import conversations as service
from apps.whatsapp.services import mask_phone, outbound

PREVIEW_LENGTH = 80
DETAIL_MESSAGES = 50
VALID_STATUSES = {value for value, _ in Conversation.Status.choices}
LAST_MESSAGE = Message.objects.filter(conversation=OuterRef("pk")).order_by("-created_at", "-id")


def _page(request) -> int:
    try:
        return min(max(int(request.query_params.get("page", "1")), 1), MAX_PAGE)
    except ValueError:
        return 1


def _name(user):
    return None if user is None else {"id": user.pk, "name": user.full_name or user.email}


def _contact(customer):
    return customer.profile_name or mask_phone(customer.wa_id)


def _kind_label(kind):
    try:
        return Message.Kind(kind).label
    except ValueError:
        return Message.Kind.OTHER.label


def _preview(message):
    if message is None:
        return None
    text = (message.text or "").strip()
    preview = text[:PREVIEW_LENGTH] if text else _kind_label(message.kind)
    return {"preview": preview, "direction": message.direction,
            "created_at": message.created_at}


def _item(conversation, last_message, user):
    level = conversation.alert_level
    return {
        "id": conversation.pk,
        "status": conversation.status,
        "contact": _contact(conversation.customer),
        "handoff_reason": conversation.handoff_reason,
        "waiting_since": conversation.waiting_since,
        "assigned_to": _name(conversation.assigned_to),
        "last_message": _preview(last_message),
        "alert_level": level,
        "alert_visible": level >= 2 or (level == 1 and conversation.assigned_to_id == user.pk),
    }


def _scoped(request):
    return (Conversation.objects.filter(restaurant=request.user.restaurant)
            .select_related("customer", "assigned_to"))


def _recent_messages(conversation, page):
    start = (page - 1) * DETAIL_MESSAGES
    rows = list(Message.objects.filter(conversation=conversation)
                .select_related("conversation__customer", "sent_by")
                .order_by("-created_at", "-id")[start:start + DETAIL_MESSAGES + 1])
    more = len(rows) > DETAIL_MESSAGES and page < MAX_PAGE
    return [_with_sender(m) for m in reversed(rows[:DETAIL_MESSAGES])], page + 1 if more else None


def _with_sender(message):
    payload = _message_payload(message)
    payload["sent_by_name"] = _name(message.sent_by)["name"] if message.sent_by else None
    return payload


def _detail(request, conversation):
    conversation = _scoped(request).get(pk=conversation.pk)
    last = Message.objects.filter(conversation=conversation).order_by("-created_at", "-id").first()
    messages, older = _recent_messages(conversation, 1)
    window_open = (conversation.last_inbound_at is not None
                   and timezone.now() - conversation.last_inbound_at <= outbound.WINDOW)
    return {
        **_item(conversation, last, request.user),
        "messages": messages,
        "older_page": older,
        "window_open": window_open,
        "timezone": request.user.restaurant.timezone,
        "can": service.permissions_for(conversation, request.user),
    }


def _not_found():
    return Response({"detail": "Conversa não encontrada."}, status=http.HTTP_404_NOT_FOUND)


def _counts(user):
    scoped = Conversation.objects.filter(restaurant=user.restaurant)
    S = Conversation.Status
    waiting = scoped.filter(status=S.WAITING_HUMAN).count()
    human = scoped.filter(status=S.HUMAN).count()
    mine = scoped.filter(status=S.HUMAN, assigned_to=user, alert_level__gte=1).count()
    everyone = scoped.filter(status=S.HUMAN, alert_level__gte=2).count()
    return {"waiting_human": waiting, "human": human, "mine_alerts": mine, "all_alerts": everyone}


@api_view(["GET"])
@permission_classes([RestaurantMember])
def list_view(request):
    wanted = request.query_params.get("status")
    if wanted is not None and wanted not in VALID_STATUSES:
        return Response({"detail": "Estado inválido."}, status=http.HTTP_400_BAD_REQUEST)
    queryset = _scoped(request).annotate(last_id=Subquery(LAST_MESSAGE.values("pk")[:1]))
    if wanted:
        queryset = queryset.filter(status=wanted)
    if wanted == Conversation.Status.WAITING_HUMAN:
        queryset = queryset.order_by(F("waiting_since").asc(nulls_last=True), "id")
    else:
        queryset = queryset.annotate(last_at=Subquery(LAST_MESSAGE.values("created_at")[:1])
                                     ).order_by(F("last_at").desc(nulls_last=True), "-id")
    page = _page(request)
    start = (page - 1) * PAGE_SIZE
    rows = list(queryset[start:start + PAGE_SIZE + 1])
    shown = rows[:PAGE_SIZE]
    messages = Message.objects.in_bulk([c.last_id for c in shown if c.last_id])
    return Response({
        "results": [_item(c, messages.get(c.last_id), request.user) for c in shown],
        "next_page": page + 1 if len(rows) > PAGE_SIZE and page < MAX_PAGE else None,
        "counts": _counts(request.user),
    })


@api_view(["GET"])
@permission_classes([RestaurantMember])
def detail_view(request, pk):
    conversation = _scoped(request).filter(pk=pk).first()
    if conversation is None:
        return _not_found()
    return Response(_detail(request, conversation))


@api_view(["GET"])
@permission_classes([RestaurantMember])
def messages_view(request, pk):
    conversation = _scoped(request).filter(pk=pk).first()
    if conversation is None:
        return _not_found()
    results, next_page = _recent_messages(conversation, _page(request))
    return Response({"results": results, "next_page": next_page})


def _run(request, pk, action, name):
    try:
        conversation = action(pk, request.user)
    except Conversation.DoesNotExist:
        return None, _not_found()
    except service.ConversationConflict as exc:
        return None, Response({"detail": exc.detail}, status=http.HTTP_409_CONFLICT)
    except PermissionError as exc:
        record_event(actor=request.user, tenant=request.user.restaurant,
                     action="authorization.denied", result=AuditEvent.Result.DENIED,
                     metadata={"permission": name, "method": request.method})
        return None, Response({"detail": str(exc)}, status=http.HTTP_403_FORBIDDEN)
    except service.ReplyRejected as exc:
        return None, Response({"detail": str(exc)}, status=http.HTTP_400_BAD_REQUEST)
    return conversation, None


def _transition(action, name):
    @api_view(["POST"])
    @permission_classes([RestaurantMember])
    def view(request, pk):
        conversation, error = _run(request, pk, action, name)
        return error or Response(_detail(request, conversation))

    return view


assume_view = _transition(service.assume, "assume")
transfer_view = _transition(service.transfer, "transfer")
close_view = _transition(service.close, "close")
return_view = _transition(service.return_to_automation, "return")


@api_view(["POST"])
@permission_classes([RestaurantMember])
def reply_view(request, pk):
    text = request.data.get("text") if hasattr(request.data, "get") else None
    if text is not None and not isinstance(text, str):
        return Response({"detail": service.REPLY_BLANK}, status=http.HTTP_400_BAD_REQUEST)
    message, error = _run(
        request, pk, lambda i, user: service.queue_human_reply(i, user, text), "reply")
    if error:
        return error
    message = (Message.objects.select_related("conversation__customer", "sent_by")
               .get(pk=message.pk))
    return Response(_with_sender(message), status=http.HTTP_201_CREATED)
