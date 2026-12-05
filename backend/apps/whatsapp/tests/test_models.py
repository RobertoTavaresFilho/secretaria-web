import pytest
from django.db import IntegrityError, transaction

from apps.whatsapp.models import Conversation, Customer, Message, WhatsAppConnection


def connect(restaurant, phone_number_id="111"):
    return WhatsAppConnection.objects.create(
        restaurant=restaurant, phone_number_id=phone_number_id, waba_id="w1",
        display_phone="+55 85 99999-0000",
    )


def test_phone_number_id_unique_across_restaurants(tenants):
    first, second = tenants
    connect(first)

    with pytest.raises(IntegrityError), transaction.atomic():
        connect(second)


def test_one_connection_per_restaurant(tenants):
    first, _ = tenants
    connect(first, "111")

    with pytest.raises(IntegrityError), transaction.atomic():
        connect(first, "222")


def test_connection_token_is_stored_encrypted(tenants):
    connection = connect(tenants[0])
    connection.set_token("EAAG-secret")
    connection.save()
    connection.refresh_from_db()

    assert "EAAG" not in connection.token_encrypted
    assert connection.get_token() == "EAAG-secret"
    assert connection.status == WhatsAppConnection.Status.CONNECTING


def test_customer_unique_per_restaurant_but_same_wa_id_allowed_in_other_restaurant(tenants):
    first, second = tenants
    Customer.objects.create(restaurant=first, wa_id="5585999990000")
    Customer.objects.create(restaurant=second, wa_id="5585999990000")

    with pytest.raises(IntegrityError), transaction.atomic():
        Customer.objects.create(restaurant=first, wa_id="5585999990000")


@pytest.fixture
def conversation(tenants):
    first, _ = tenants
    customer = Customer.objects.create(restaurant=first, wa_id="5585999990000")
    return Conversation.objects.create(restaurant=first, customer=customer)


def make_message(conversation, **kwargs):
    return Message.objects.create(
        restaurant=conversation.restaurant, conversation=conversation,
        direction=Message.Direction.OUTBOUND, kind=Message.Kind.TEXT, **kwargs,
    )


def test_single_welcome_constraint(conversation):
    make_message(conversation, is_welcome=True)
    make_message(conversation, is_welcome=False)

    with pytest.raises(IntegrityError), transaction.atomic():
        make_message(conversation, is_welcome=True)


def test_provider_message_id_unique(conversation):
    make_message(conversation, provider_message_id="wamid.1")
    make_message(conversation)
    make_message(conversation)

    with pytest.raises(IntegrityError), transaction.atomic():
        make_message(conversation, provider_message_id="wamid.1")
