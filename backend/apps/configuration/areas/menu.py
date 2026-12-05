import uuid

from django.db import transaction
from rest_framework import serializers

from apps.configuration.areas.base import Area, check_keys, register
from apps.configuration.models import MenuCategory, MenuItem, MenuVersion

MAX_PRICE_CENTS = 2_147_483_647  # PositiveIntegerField upper bound


class MenuItemSerializer(serializers.Serializer):
    key = serializers.UUIDField(allow_null=True, default=None)
    name = serializers.CharField(max_length=160)
    description = serializers.CharField(allow_blank=True, default="")
    price_cents = serializers.IntegerField(min_value=1, max_value=MAX_PRICE_CENTS,
                                           allow_null=True, default=None)
    position = serializers.IntegerField(min_value=0, max_value=MAX_PRICE_CENTS, default=0)


class MenuCategorySerializer(serializers.Serializer):
    key = serializers.UUIDField(allow_null=True, default=None)
    name = serializers.CharField(max_length=120)
    position = serializers.IntegerField(min_value=0, max_value=MAX_PRICE_CENTS, default=0)
    items = MenuItemSerializer(many=True, default=list)


class MenuSerializer(serializers.Serializer):
    categories = MenuCategorySerializer(many=True, default=list)

    def validate_categories(self, categories):
        # A key is only accepted when this restaurant already owns it in some version, so a
        # client cannot adopt another tenant's keys.
        restaurant = self.context["restaurant"]
        known_categories = set(MenuCategory.objects.filter(version__restaurant=restaurant)
                               .values_list("key", flat=True))
        known_items = set(MenuItem.objects.filter(version__restaurant=restaurant)
                          .values_list("key", flat=True))
        check_keys([c["key"] for c in categories], known_categories,
                   "Há categorias repetidas.", "Categoria desconhecida.")
        check_keys([i["key"] for c in categories for i in c["items"]], known_items,
                   "Há itens repetidos.", "Item desconhecido.")
        return categories


class MenuArea(Area):
    slug = "menu"
    version_model = MenuVersion
    content_serializer = MenuSerializer

    def serialize(self, version) -> dict:
        categories = version.categories.prefetch_related("items").order_by("position", "id")
        return {"categories": [{
            "key": str(category.key),
            "name": category.name,
            "position": category.position,
            "items": [{
                "key": str(item.key),
                "name": item.name,
                "description": item.description,
                "price_cents": item.price_cents,
                "position": item.position,
            } for item in sorted(category.items.all(), key=lambda i: (i.position, i.id))],
        } for category in categories]}

    @transaction.atomic
    def write(self, version, content: dict) -> None:
        version.categories.all().delete()  # items go with their categories
        for position, data in enumerate(content.get("categories", [])):
            category = MenuCategory.objects.create(
                version=version, key=data.get("key") or uuid.uuid4(), name=data["name"],
                position=data.get("position", position))
            MenuItem.objects.bulk_create(
                MenuItem(version=version, category=category, key=item.get("key") or uuid.uuid4(),
                         name=item["name"], description=item.get("description", ""),
                         price_cents=item.get("price_cents"),
                         position=item.get("position", index))
                for index, item in enumerate(data.get("items", [])))

    def flatten(self, content: dict) -> dict[str, object]:
        flat: dict[str, object] = {}
        for category in content["categories"]:
            flat[f"category:{category['key']}"] = (category["name"], category["position"])
            for item in category["items"]:
                flat[f"item:{item['key']}"] = (
                    item["name"], item["description"], item["price_cents"],
                    category["key"], item["position"])
        return flat


register(MenuArea())
