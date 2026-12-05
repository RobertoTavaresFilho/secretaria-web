from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.audit.services import record_event
from apps.tenants.permissions import CanManageRestaurantSettings, CanViewConfiguration
from apps.tenants.validators import normalize_cnpj, validate_timezone


class RestaurantProfileSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=180)
    phone = serializers.CharField(max_length=32, allow_blank=True)
    address = serializers.CharField(max_length=255, allow_blank=True)
    cnpj = serializers.CharField(max_length=32, allow_blank=True)
    timezone = serializers.CharField(max_length=64)
    profile_complete = serializers.BooleanField(read_only=True)

    def validate_cnpj(self, value):
        try:
            return normalize_cnpj(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc

    def validate_timezone(self, value):
        try:
            validate_timezone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return value


class ProfilePermission(BasePermission):
    """GET for admin and manager, PATCH only for settings managers (denials are audited)."""

    def has_permission(self, request, view):
        cls = CanViewConfiguration if request.method in ("GET", "HEAD", "OPTIONS") \
            else CanManageRestaurantSettings
        return cls().has_permission(request, view)


@api_view(["GET", "PATCH"])
@permission_classes([ProfilePermission])
def restaurant_profile_view(request):
    restaurant = request.user.restaurant
    if request.method == "PATCH":
        serializer = RestaurantProfileSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changes = serializer.validated_data
        with transaction.atomic():
            for field, value in changes.items():
                setattr(restaurant, field, value)
            restaurant.save(update_fields=list(changes) or None)
            record_event(actor=request.user, tenant=restaurant,
                         action="restaurant.profile_updated", target_type="restaurant",
                         target_id=restaurant.pk, metadata={"fields": sorted(changes)})
    return Response(RestaurantProfileSerializer(restaurant).data)
