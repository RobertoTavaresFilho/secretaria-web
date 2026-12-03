from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.audit.models import AuditEvent
from apps.tenants.permissions import CanManageEmployees

MAX_EVENTS = 200


@api_view(["GET"])
@permission_classes([CanManageEmployees])
def audit_event_list_view(request):
    events = AuditEvent.objects.filter(restaurant_id=request.user.restaurant_id)[:MAX_EVENTS]
    return Response([
        {
            "id": e.pk,
            "actorId": e.actor_id,
            "action": e.action,
            "result": e.result,
            "targetType": e.target_type,
            "targetId": e.target_id,
            "metadata": e.metadata,
            "createdAt": e.created_at.isoformat(),
        }
        for e in events
    ])
