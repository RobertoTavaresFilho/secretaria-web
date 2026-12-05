import uuid

import pytest

from apps.configuration.services.read import published_knowledge

URL = "/api/config/knowledge/"
DRAFT = f"{URL}draft/"
SECTIONS = ["location", "contact", "parking", "payment_methods", "rodizio", "additional_info"]


@pytest.fixture
def admin(people, client_for):
    client = client_for(people["admin"])
    client.post(DRAFT)
    return client


def faq(question="Aceita cartão?", answer="Sim.", key=None, position=0):
    return {"key": key, "question": question, "answer": answer, "position": position}


def put(client, sections=None, faqs=()):
    return client.put(DRAFT, {"sections": sections or {}, "faqs": list(faqs)}, format="json")


@pytest.mark.django_db
def test_sections_and_faqs_round_trip(admin):
    response = put(admin, {"location": "Centro", "parking": "  ", "contact": "11 99999-0000"},
                   [faq(), faq("Tem rodízio?", "Tem.", position=1)])

    assert response.status_code == 200, response.content
    content = response.json()["content"]
    # Every section key is always present ("" when empty), so form inputs stay controlled.
    assert content["sections"] == {**dict.fromkeys(SECTIONS, ""), "location": "Centro",
                                   "contact": "11 99999-0000"}
    assert [f["question"] for f in content["faqs"]] == ["Aceita cartão?", "Tem rodízio?"]
    assert all(uuid.UUID(f["key"]) for f in content["faqs"])
    assert response.json()["changes"] == {"added": 4, "changed": 0, "removed": 0}


@pytest.mark.django_db
def test_faq_key_is_kept_and_edit_counts_as_change(admin):
    first = put(admin, faqs=[faq()]).json()["content"]["faqs"][0]
    assert admin.post(f"{URL}publish/").status_code == 200
    admin.post(DRAFT)

    response = put(admin, faqs=[faq(answer="Somente crédito.", key=first["key"])])

    assert response.json()["content"]["faqs"][0]["key"] == first["key"]
    assert response.json()["changes"] == {"added": 0, "changed": 1, "removed": 0}


@pytest.mark.django_db
@pytest.mark.parametrize("bad", [faq(question=""), faq(answer=""), faq(answer="   ")])
def test_empty_faq_rejected(admin, bad):
    assert put(admin, faqs=[bad]).status_code == 400


@pytest.mark.django_db
def test_unknown_and_repeated_faq_keys_rejected(admin, people, client_for):
    other = client_for(people["foreign_admin"])
    other.post(DRAFT)
    foreign = put(other, faqs=[faq()]).json()["content"]["faqs"][0]["key"]

    assert put(admin, faqs=[faq(key=foreign)]).status_code == 400
    unknown = put(admin, faqs=[faq(key=str(uuid.uuid4()))])
    assert unknown.status_code == 400
    assert unknown.json() == {"faqs": ["Pergunta desconhecida."]}
    key = put(admin, faqs=[faq()]).json()["content"]["faqs"][0]["key"]
    repeated = put(admin, faqs=[faq(key=key), faq(key=key)])
    assert repeated.status_code == 400
    assert repeated.json() == {"faqs": ["Há perguntas repetidas."]}


@pytest.mark.django_db
def test_published_knowledge_ignores_draft(admin, tenants):
    assert published_knowledge(tenants[0]) is None
    put(admin, {"location": "Centro"}, [faq()])
    admin.post(f"{URL}publish/")
    admin.post(DRAFT)
    put(admin, {"location": "Outro lugar"})

    published = published_knowledge(tenants[0])

    assert published["sections"] == {**dict.fromkeys(SECTIONS, ""), "location": "Centro"}
    assert [f["question"] for f in published["faqs"]] == ["Aceita cartão?"]


@pytest.mark.django_db
def test_empty_sections_are_not_stored(admin):
    from apps.configuration.models import KnowledgeSection

    put(admin, {"location": "Centro", "parking": ""})

    assert list(KnowledgeSection.objects.values_list("category", flat=True)) == ["location"]
