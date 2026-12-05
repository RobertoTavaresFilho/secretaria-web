import uuid

from django.conf import settings
from django.db import models

from apps.configuration.models.base import AreaVersion, version_constraints
from apps.tenants.querysets import TenantScopedQuerySet


class MenuVersion(AreaVersion):
    class Meta:
        constraints = version_constraints("menu_version")


class MenuCategory(models.Model):
    version = models.ForeignKey(MenuVersion, on_delete=models.CASCADE, related_name="categories")
    key = models.UUIDField(default=uuid.uuid4)
    name = models.CharField(max_length=120)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["version", "key"], name="menu_category_unique_key"),
        ]


class MenuItem(models.Model):
    version = models.ForeignKey(MenuVersion, on_delete=models.CASCADE, related_name="items")
    category = models.ForeignKey(MenuCategory, on_delete=models.CASCADE, related_name="items")
    key = models.UUIDField(default=uuid.uuid4)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    price_cents = models.PositiveIntegerField(null=True, blank=True)  # null = included in rodízio
    position = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["version", "key"], name="menu_item_unique_key"),
            models.CheckConstraint(
                condition=models.Q(price_cents__isnull=True) | models.Q(price_cents__gt=0),
                name="menu_item_price_positive"),
        ]


class MenuItemUnavailability(models.Model):
    """An item marked as sold out for one local date; it expires on its own at midnight."""

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    item_key = models.UUIDField()
    unavailable_on = models.DateField()
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantScopedQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "item_key", "unavailable_on"],
                                    name="menu_unavailability_unique"),
        ]
