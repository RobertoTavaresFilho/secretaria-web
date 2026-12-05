from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.configuration.areas.base import AREAS
from apps.configuration.services import versioning
from apps.configuration.services.read import reservations_enabled
from apps.tenants.permissions import CanManageRestaurantSettings
from apps.whatsapp.models import WhatsAppConnection


@api_view(["GET"])
@permission_classes([CanManageRestaurantSettings])
def status_view(request):
    """First-steps checklist: what is already published and what is still a draft."""
    restaurant = request.user.restaurant
    connection = WhatsAppConnection.objects.filter(restaurant=restaurant).first()
    return Response({
        "profile_complete": restaurant.profile_complete,
        "areas": {slug: {
            "published": versioning.published_version(area, restaurant) is not None,
            "has_draft": versioning.get_draft(area, restaurant) is not None,
        } for slug, area in AREAS.items()},
        "reservations_enabled": reservations_enabled(restaurant),
        "whatsapp": connection.status if connection is not None else "not_connected",
    })
