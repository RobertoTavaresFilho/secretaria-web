import uuid

from django.db import models

from apps.configuration.models.base import AreaVersion, version_constraints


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
