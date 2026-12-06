from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.assistant.availability import assistant_available
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.tenants.permissions import CanManageRestaurantSettings, CanViewConfiguration
from apps.whatsapp.models import Message, WhatsAppConnection
from apps.whatsapp.services import connection as connection_service
from apps.whatsapp.services import mask_phone

PAGE_SIZE = 30
MAX_PAGE = 10_000
NOT_CONNECTED = {"detail": "O WhatsApp ainda não foi conectado."}
ASSISTANT_UNAVAILABLE = {"detail": "Respostas automáticas indisponíveis neste servidor."}


class SettingsSerializer(serializers.Serializer):
    assistant_name = serializers.CharField(max_length=60, required=False, allow_blank=True)
    welcome_message = serializers.CharField(max_length=1000, required=False, allow_blank=True,
                                            trim_whitespace=False)
    assistant_enabled = serializers.BooleanField(required=False)


def _connection_payload(connection, restaurant):
    # `timezone` lets the panel show instants in the restaurant's zone, not the browser's.
    if connection is None:
        return {"status": "not_connected", "display_phone": None, "failure_reason": "",
                "assistant_name": "", "welcome_message": "", "welcome_configured": False,
                "timezone": restaurant.timezone, "assistant_enabled": False,
                "assistant_available": assistant_available()}
    return {
        "status": connection.status,
        "display_phone": connection.display_phone or None,
        "failure_reason": connection.failure_reason,
        "assistant_name": connection.assistant_name,
        "welcome_message": connection.welcome_message,
        "welcome_configured": bool(connection.welcome_message.strip()),
        "timezone": restaurant.timezone,
        "assistant_enabled": connection.assistant_enabled,
        "assistant_available": assistant_available(),
    }


def _connection_of(request):
    return WhatsAppConnection.objects.filter(restaurant=request.user.restaurant).first()


@api_view(["GET"])
@permission_classes([CanViewConfiguration])
def overview_view(request):
    return Response(_connection_payload(_connection_of(request), request.user.restaurant))


@api_view(["PATCH"])
@permission_classes([CanManageRestaurantSettings])
def settings_view(request):
    connection = _connection_of(request)
    if connection is None:
        return Response(NOT_CONNECTED, status=status.HTTP_404_NOT_FOUND)
    serializer = SettingsSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    toggle = data.get("assistant_enabled")
    if toggle is not None:
        if request.user.role != request.user.Role.ADMIN:
            record_event(actor=request.user, tenant=request.user.restaurant,
                         action="authorization.denied", result=AuditEvent.Result.DENIED,
                         metadata={"permission": "assistant_toggle", "method": request.method})
            return Response(
                {"detail": "Apenas o administrador pode alterar as respostas automáticas."},
                status=status.HTTP_403_FORBIDDEN)
        if toggle and not assistant_available():
            return Response(ASSISTANT_UNAVAILABLE, status=status.HTTP_400_BAD_REQUEST)
    if data:
        for field, value in data.items():
            setattr(connection, field, value)
        connection.save(update_fields=[*data, "updated_at"])
        record_event(actor=request.user, tenant=request.user.restaurant,
                     action="whatsapp.settings_updated", target_type="whatsapp_connection",
                     target_id=connection.pk, metadata={"fields": sorted(data)})
        if toggle is not None:
            record_event(actor=request.user, tenant=request.user.restaurant,
                         action="whatsapp.assistant_enabled" if toggle
                         else "whatsapp.assistant_disabled",
                         target_type="whatsapp_connection", target_id=connection.pk)
    return Response(_connection_payload(connection, request.user.restaurant))


@api_view(["POST"])
@permission_classes([CanManageRestaurantSettings])
def disconnect_view(request):
    connection = _connection_of(request)
    if connection is None:
        return Response(NOT_CONNECTED, status=status.HTTP_404_NOT_FOUND)
    if connection.status == WhatsAppConnection.Status.DISCONNECTED:
        return Response({"detail": "O WhatsApp já está desconectado."},
                        status=status.HTTP_400_BAD_REQUEST)
    connection_service.disconnect(connection, request.user)
    return Response(_connection_payload(connection, request.user.restaurant))


def _message_payload(message):
    customer = message.conversation.customer
    return {
        "id": message.pk,
        "direction": message.direction,
        "kind": message.kind,
        "text": message.text,
        "transcript": message.transcript,
        "is_welcome": message.is_welcome,
        "contact": customer.profile_name or mask_phone(customer.wa_id),
        "created_at": message.created_at,
        "status": message.status,
        "failure_reason": message.failure_reason,
    }


@api_view(["GET"])
@permission_classes([CanViewConfiguration])
def messages_view(request):
    try:
        page = min(max(int(request.query_params.get("page", "1")), 1), MAX_PAGE)
    except ValueError:
        page = 1
    start = (page - 1) * PAGE_SIZE
    rows = list(
        Message.objects.filter(restaurant=request.user.restaurant)
        .select_related("conversation__customer")
        .order_by("-created_at", "-id")[start:start + PAGE_SIZE + 1]
    )
    return Response({
        "results": [_message_payload(m) for m in rows[:PAGE_SIZE]],
        "next_page": page + 1 if len(rows) > PAGE_SIZE and page < MAX_PAGE else None,
    })
