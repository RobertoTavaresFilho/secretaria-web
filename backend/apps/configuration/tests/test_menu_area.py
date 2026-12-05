import uuid

import pytest

from apps.configuration.models import MenuItem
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
                                  "included_in_rodizio"}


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
    response = admin.put(DRAFT, {"categories": [twice]}, format="json")
    assert response.status_code == 400
    assert response.json() == {"categories": ["Há itens repetidos."]}
    same_cat = [category([], key=cat["key"]), category([], "Outra", key=cat["key"], position=1)]
    response = admin.put(DRAFT, {"categories": same_cat}, format="json")
    assert response.status_code == 400
    assert response.json() == {"categories": ["Há categorias repetidas."]}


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
    assert response.json() == {"categories": ["Item desconhecido."]}
    response = put(admin, category([], key=str(uuid.uuid4())))
    assert response.json() == {"categories": ["Categoria desconhecida."]}


def test_sold_out_feature_was_removed(admin):
    content = publish(admin, category([item()]))
    key = content["categories"][0]["items"][0]["key"]

    response = admin.post(f"{URL}items/{key}/availability/", {"available": False}, format="json")

    assert response.status_code == 404
    assert "available" not in admin.get(URL).json()["published"]["categories"][0]["items"][0]


def test_unpublished_draft_items_not_in_published_menu(people, admin):
    restaurant = people["admin"].restaurant
    assert published_menu(restaurant) is None

    publish(admin, category([item("Publicado")]))
    admin.post(DRAFT)
    put(admin, category([item("Publicado"), item("Rascunho", position=1)]))

    names = [i["name"] for i in published_menu(restaurant)[0]["items"]]
    assert names == ["Publicado"]
    assert MenuItem.objects.filter(name="Rascunho").exists()
