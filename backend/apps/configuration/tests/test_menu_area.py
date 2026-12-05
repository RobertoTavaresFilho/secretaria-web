import uuid
from datetime import datetime, timezone

import pytest

from apps.audit.models import AuditEvent
from apps.configuration.models import MenuItem, MenuItemUnavailability
from apps.configuration.services.read import published_menu

URL = "/api/config/menu/"
DRAFT = f"{URL}draft/"


@pytest.fixture
def admin(people, client_for):
    client = client_for(people["admin"])
    client.post(DRAFT)
    return client


def item(name="Suco", price=900, key=None, position=0, description=""):
    return {"key": key, "name": name, "description": description, "price_cents": price,
            "position": position}


def category(items, name="Bebidas", key=None, position=0):
    return {"key": key, "name": name, "position": position, "items": items}


def put(client, *categories):
    return client.put(DRAFT, {"categories": list(categories)}, format="json")


def publish(client, *categories):
    response = put(client, *categories)
    assert response.status_code == 200, response.content
    assert client.post(f"{URL}publish/").status_code == 200
    return response.json()["content"]


def availability(client, key, available):
    return client.post(f"{URL}items/{key}/availability/", {"available": available},
                       format="json")


def test_new_items_get_keys_and_keys_survive_publish(admin):
    content = publish(admin, category([item()]))
    cat_key = content["categories"][0]["key"]
    item_key = content["categories"][0]["items"][0]["key"]
    assert uuid.UUID(cat_key) and uuid.UUID(item_key)

    admin.post(DRAFT)
    copied = admin.get(DRAFT).json()["content"]
    assert copied["categories"][0]["key"] == cat_key
    assert copied["categories"][0]["items"][0]["key"] == item_key

    renamed = category([item("Suco de laranja", key=item_key)], key=cat_key)
    assert admin.put(DRAFT, {"categories": [renamed]}, format="json").status_code == 200
    assert admin.post(f"{URL}publish/").status_code == 200
    final = admin.get(URL).json()["published"]
    assert final["categories"][0]["items"][0]["key"] == item_key
    assert final["categories"][0]["items"][0]["name"] == "Suco de laranja"


def test_item_without_price_is_included_in_rodizio(admin, people):
    publish(admin, category([item("Sushi", price=None), item("Suco", 900, position=1)]))

    menu = published_menu(people["admin"].restaurant)

    items = {i["name"]: i for i in menu[0]["items"]}
    assert items["Sushi"]["included_in_rodizio"] is True
    assert items["Sushi"]["price_cents"] is None
    assert items["Suco"]["included_in_rodizio"] is False
    assert set(items["Suco"]) == {"key", "name", "description", "price_cents",
                                  "included_in_rodizio", "available"}


@pytest.mark.parametrize("price", [0, -5])
def test_zero_or_negative_price_rejected_and_draft_unchanged(admin, price):
    ok = put(admin, category([item()]))
    assert ok.status_code == 200
    before = admin.get(DRAFT).json()["content"]

    assert put(admin, category([item(price=price)])).status_code == 400
    assert admin.get(DRAFT).json()["content"] == before


def test_blank_name_rejected(admin):
    assert put(admin, category([item(name="  ")])).status_code == 400
    assert put(admin, category([item()], name="")).status_code == 400


def test_duplicate_key_rejected(admin):
    content = publish(admin, category([item()]))
    cat = content["categories"][0]
    key = cat["items"][0]["key"]

    twice = category([item(key=key), item("Outro", key=key, position=1)], key=cat["key"])
    assert admin.put(DRAFT, {"categories": [twice]}, format="json").status_code == 400
    same_cat = [category([], key=cat["key"]), category([], "Outra", key=cat["key"], position=1)]
    assert admin.put(DRAFT, {"categories": same_cat}, format="json").status_code == 400


def test_foreign_item_key_rejected_in_put(people, client_for, admin):
    foreign = client_for(people["foreign_admin"])
    foreign.post(DRAFT)
    other = publish(foreign, category([item("Segredo")]))
    foreign_item = other["categories"][0]["items"][0]["key"]
    foreign_cat = other["categories"][0]["key"]

    assert put(admin, category([item(key=foreign_item)])).status_code == 400
    assert put(admin, category([], key=foreign_cat)).status_code == 400


def test_unknown_key_rejected(admin):
    response = put(admin, category([item(key=str(uuid.uuid4()))]))

    assert response.status_code == 400
    assert "Item desconhecido" in str(response.json())


def test_sold_out_resets_at_local_midnight(people, client_for, admin, monkeypatch):
    content = publish(admin, category([item()]))
    key = content["categories"][0]["items"][0]["key"]
    restaurant = people["admin"].restaurant
    restaurant.timezone = "America/Sao_Paulo"
    restaurant.save()
    # 2026-12-03T02:30Z is 23:30 of Dec 2 in Sao Paulo.
    monkeypatch.setattr("django.utils.timezone.now",
                        lambda: datetime(2026, 12, 3, 2, 30, tzinfo=timezone.utc))
    assert availability(client_for(people["admin"]), key, False).status_code == 200

    late = published_menu(restaurant, now=datetime(2026, 12, 3, 2, 45, tzinfo=timezone.utc))
    after_midnight = published_menu(restaurant,
                                    now=datetime(2026, 12, 3, 3, 5, tzinfo=timezone.utc))

    assert late[0]["items"][0]["available"] is False
    assert after_midnight[0]["items"][0]["available"] is True


def test_availability_toggle_is_idempotent_and_reflected_in_get(people, admin):
    content = publish(admin, category([item()]))
    key = content["categories"][0]["items"][0]["key"]

    for _ in range(2):
        response = availability(admin, key, False)
        assert response.status_code == 200
        assert response.json() == {"item_key": key, "available": False}
    assert MenuItemUnavailability.objects.count() == 1
    assert admin.get(URL).json()["published"]["categories"][0]["items"][0]["available"] is False

    assert availability(admin, key, True).json() == {"item_key": key, "available": True}
    assert MenuItemUnavailability.objects.count() == 0
    assert admin.get(URL).json()["published"]["categories"][0]["items"][0]["available"] is True


def test_availability_requires_published_item_of_own_tenant(people, client_for, admin):
    foreign = client_for(people["foreign_admin"])
    foreign.post(DRAFT)
    other = publish(foreign, category([item("Segredo")]))
    foreign_key = other["categories"][0]["items"][0]["key"]
    draft_only = put(admin, category([item("Rascunho")])).json()["content"]
    draft_key = draft_only["categories"][0]["items"][0]["key"]

    assert availability(admin, foreign_key, False).status_code == 404
    assert availability(admin, draft_key, False).status_code == 404
    assert MenuItemUnavailability.objects.count() == 0


def test_availability_is_admin_only_and_audited(people, client_for, admin):
    content = publish(admin, category([item()]))
    key = content["categories"][0]["items"][0]["key"]

    assert availability(client_for(people["manager"]), key, False).status_code == 403
    assert not AuditEvent.objects.filter(action="menu.item_availability_changed").exists()

    assert availability(admin, key, False).status_code == 200
    event = AuditEvent.objects.get(action="menu.item_availability_changed")
    assert event.actor == people["admin"]
    assert event.metadata == {"item_key": key, "available": False}


def test_availability_rejects_non_boolean_body(admin):
    content = publish(admin, category([item()]))
    key = content["categories"][0]["items"][0]["key"]

    assert admin.post(f"{URL}items/{key}/availability/", {}, format="json").status_code == 400


def test_unpublished_draft_items_not_in_published_menu(people, admin):
    restaurant = people["admin"].restaurant
    assert published_menu(restaurant) is None

    publish(admin, category([item("Publicado")]))
    admin.post(DRAFT)
    put(admin, category([item("Publicado"), item("Rascunho", position=1)]))

    names = [i["name"] for i in published_menu(restaurant)[0]["items"]]
    assert names == ["Publicado"]
    assert MenuItem.objects.filter(name="Rascunho").exists()
