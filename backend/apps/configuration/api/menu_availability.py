from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.audit.services import record_event
from apps.configuration.areas.base import get_area
from apps.configuration.models import MenuItem, MenuItemUnavailability
from apps.configuration.services import versioning
from apps.configuration.services.clock import local_today
from apps.tenants.permissions import CanManageMenu


class AvailabilitySerializer(serializers.Serializer):
    available = serializers.BooleanField()


@api_view(["POST"])
@permission_classes([CanManageMenu])
def availability_view(request, item_key):
    """Mark a published item as sold out for today (restaurant's local date), or undo it."""
    user = request.user
    restaurant = user.restaurant
    serializer = AvailabilitySerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    available = serializer.validated_data["available"]

    published = versioning.published_version(get_area("menu"), restaurant)
    if published is None or not MenuItem.objects.filter(version=published,
                                                        key=item_key).exists():
        return Response({"detail": "Item não encontrado no cardápio publicado."},
                        status=status.HTTP_404_NOT_FOUND)

    today = local_today(restaurant)
    records = MenuItemUnavailability.objects.filter(restaurant=restaurant, item_key=item_key,
                                                    unavailable_on=today)
    if available:
        records.delete()
    else:
        records.get_or_create(defaults={"marked_by": user}, restaurant=restaurant,
                              item_key=item_key, unavailable_on=today)
    record_event(actor=user, tenant=restaurant, action="menu.item_availability_changed",
                 target_type="menu_item", target_id=item_key,
                 metadata={"item_key": str(item_key), "available": available})
    return Response({"item_key": str(item_key), "available": available})
