from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.identity.models import User
from apps.whatsapp import graph
from apps.whatsapp.models import WhatsAppConnection

Status = WhatsAppConnection.Status


def connect(*, restaurant, phone_number_id, waba_id, display_phone, token):
    """Verify the number with Meta, then save the connection as `connecting`.

    Returns (connection, reconnected). Raises GraphError without saving anything.
    """
    other = WhatsAppConnection.objects.filter(phone_number_id=phone_number_id)
    if other.exclude(restaurant=restaurant).exists():
        raise ValueError("Este número já está vinculado a outro restaurante.")

    probe = WhatsAppConnection(phone_number_id=phone_number_id)
    probe.set_token(token)
    graph.get_graph_client(probe).get_phone_number()

    with transaction.atomic():
        connection = WhatsAppConnection.objects.filter(restaurant=restaurant).first()
        reconnect = connection is not None
        if connection is None:
            connection = WhatsAppConnection(restaurant=restaurant)
        connection.phone_number_id = phone_number_id
        connection.waba_id = waba_id
        connection.display_phone = display_phone
        connection.set_token(token)
        connection.status = Status.CONNECTING
        connection.failure_reason = ""
        connection.save()
        record_event(actor=None, tenant=restaurant, action="whatsapp.connected",
                     target_type="whatsapp_connection", target_id=connection.pk,
                     metadata={"reconnect": reconnect})
    return connection, reconnect


def _transition(connection, allowed, new_status, **fields) -> bool:
    changed = WhatsAppConnection.objects.filter(
        pk=connection.pk, status__in=allowed
    ).update(status=new_status, **fields)
    if changed:
        connection.refresh_from_db()
    return bool(changed)


def mark_active(connection) -> bool:
    return _transition(connection, [Status.CONNECTING], Status.ACTIVE,
                       activated_at=timezone.now(), failure_reason="")


def mark_failed(connection, reason: str) -> bool:
    changed = _transition(connection, [Status.ACTIVE, Status.CONNECTING], Status.FAILED,
                          failure_reason=reason[:200])
    if not changed:
        return False
    record_event(actor=None, tenant=connection.restaurant, action="whatsapp.connection_failed",
                 target_type="whatsapp_connection", target_id=connection.pk,
                 metadata={"reason": reason}, result=AuditEvent.Result.FAILURE)
    recipients = list(User.objects.filter(
        restaurant=connection.restaurant, role=User.Role.ADMIN, is_active=True
    ).values_list("email", flat=True))
    if recipients:
        send_mail(
            subject="WhatsApp do restaurante com falha",
            message=(
                "A conexão do WhatsApp do seu restaurante apresentou falha e as respostas "
                "automáticas foram interrompidas. As mensagens recebidas continuam sendo "
                "registradas.\nPeça à equipe da Secretaria Web para refazer a conexão."
            ),
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
            recipient_list=recipients,
            fail_silently=True,
        )
    return True


def disconnect(connection, actor) -> None:
    connection.status = Status.DISCONNECTED
    connection.save(update_fields=["status", "updated_at"])
    record_event(actor=actor, tenant=connection.restaurant, action="whatsapp.disconnected",
                 target_type="whatsapp_connection", target_id=connection.pk)
