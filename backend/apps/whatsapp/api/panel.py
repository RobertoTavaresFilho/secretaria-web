from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.audit.services import record_event
from apps.tenants.permissions import CanManageRestaurantSettings, CanViewConfiguration
from apps.whatsapp.models import Message, WhatsAppConnection
from apps.whatsapp.services import connection as connection_service
from apps.whatsapp.services import mask_phone

PAGE_SIZE = 30
NOT_CONNECTED = {"detail": "O WhatsApp ainda não foi conectado."}


class SettingsSerializer(serializers.Serializer):
    assistant_name = serializers.CharField(max_length=60, required=False, allow_blank=True)
    welcome_message = serializers.CharField(max_length=1000, required=False, allow_blank=True,
                                            trim_whitespace=False)


def _connection_payload(connection):
    if connection is None:
        return {"status": "not_connected", "display_phone": None, "failure_reason": "",
                "assistant_name": "", "welcome_message": "", "welcome_configured": False}
    return {
        "status": connection.status,
        "display_phone": connection.display_phone or None,
        "failure_reason": connection.failure_reason,
        "assistant_name": connection.assistant_name,
        "welcome_message": connection.welcome_message,
        "welcome_configured": bool(connection.welcome_message.strip()),
    }


def _connection_of(request):
    return WhatsAppConnection.objects.filter(restaurant=request.user.restaurant).first()


@api_view(["GET"])
@permission_classes([CanViewConfiguration])
def overview_view(request):
    return Response(_connection_payload(_connection_of(request)))


@api_view(["PATCH"])
@permission_classes([CanManageRestaurantSettings])
def settings_view(request):
    connection = _connection_of(request)
    if connection is None:
        return Response(NOT_CONNECTED, status=status.HTTP_404_NOT_FOUND)
    serializer = SettingsSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    if data:
        for field, value in data.items():
            setattr(connection, field, value)
        connection.save(update_fields=[*data, "updated_at"])
        record_event(actor=request.user, tenant=request.user.restaurant,
                     action="whatsapp.settings_updated", target_type="whatsapp_connection",
                     target_id=connection.pk, metadata={"fields": sorted(data)})
    return Response(_connection_payload(connection))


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
    return Response(_connection_payload(connection))


def _message_payload(message):
    customer = message.conversation.customer
    return {
        "id": message.pk,
        "direction": message.direction,
        "kind": message.kind,
        "text": message.text,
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
        page = max(int(request.query_params.get("page", "1")), 1)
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
        "next_page": page + 1 if len(rows) > PAGE_SIZE else None,
    })
