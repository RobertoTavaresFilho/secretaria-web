import pytest

from apps.audit.models import AuditEvent
from apps.whatsapp.models import Conversation, ConversationEvent, Customer, Message
from apps.whatsapp.services import conversations as svc

S = Conversation.Status


@pytest.fixture
def conv(tenants):
    customer = Customer.objects.create(restaurant=tenants[0], wa_id="5511999990001")
    return Conversation.objects.create(restaurant=tenants[0], customer=customer)


def inbound(conv, kind="text", text="segredo-do-cliente"):
    return Message.objects.create(restaurant=conv.restaurant, conversation=conv,
                                  direction="inbound", kind=kind, text=text)


def test_route_inbound_text_moves_to_waiting_with_reason(conv):
    assert svc.route_inbound(conv, inbound(conv)) is True
    conv.refresh_from_db()
    assert conv.status == S.WAITING_HUMAN
    assert conv.handoff_reason == svc.REASON_NO_AUTOMATION
    assert conv.waiting_since is not None
    assert conv.assigned_to is None and conv.alert_level == 0
    assert ConversationEvent.objects.filter(conversation=conv, kind="handoff").count() == 1


@pytest.mark.parametrize("kind", list(svc.REASONS_BY_KIND))
def test_route_inbound_media_uses_kind_reason(conv, kind):
    assert svc.route_inbound(conv, inbound(conv, kind=kind)) is True
    conv.refresh_from_db()
    assert conv.handoff_reason == svc.REASONS_BY_KIND[kind]


def test_route_inbound_from_closed(conv):
    Conversation.objects.filter(pk=conv.pk).update(status=S.CLOSED)
    conv.refresh_from_db()
    assert svc.route_inbound(conv, inbound(conv)) is True
    conv.refresh_from_db()
    assert conv.status == S.WAITING_HUMAN


@pytest.mark.parametrize("status", [S.WAITING_HUMAN, S.HUMAN])
def test_route_inbound_noop_when_waiting_or_human(conv, status):
    Conversation.objects.filter(pk=conv.pk).update(status=status)
    conv.refresh_from_db()
    assert svc.route_inbound(conv, inbound(conv)) is False
    conv.refresh_from_db()
    assert conv.status == status
    assert not ConversationEvent.objects.filter(conversation=conv).exists()


@pytest.mark.parametrize("status", [S.AUTOMATION, S.WAITING_HUMAN, S.CLOSED])
def test_assume_from_each_allowed_state(conv, people, status):
    Conversation.objects.filter(pk=conv.pk).update(status=status, alert_level=2)
    result = svc.assume(conv.pk, people["attendant"])
    assert result.status == S.HUMAN
    assert result.assigned_to == people["attendant"]
    assert result.assigned_at and result.last_human_activity_at
    assert result.alert_level == 0
    assert ConversationEvent.objects.filter(conversation=conv, kind="assigned").exists()


def test_assume_conflict_messages(conv, people):
    svc.assume(conv.pk, people["attendant"])
    with pytest.raises(svc.ConversationConflict) as other:
        svc.assume(conv.pk, people["manager"])
    assert other.value.detail == "Outra pessoa já assumiu esta conversa."
    with pytest.raises(svc.ConversationConflict) as own:
        svc.assume(conv.pk, people["attendant"])
    assert own.value.detail == "Você já está atendendo esta conversa."


def test_foreign_tenant_is_not_found(conv, people):
    with pytest.raises(Conversation.DoesNotExist):
        svc.assume(conv.pk, people["foreign_admin"])


def test_transfer_only_admin_or_manager(conv, people):
    svc.assume(conv.pk, people["attendant"])
    with pytest.raises(PermissionError):
        svc.transfer(conv.pk, people["attendant"])
    result = svc.transfer(conv.pk, people["manager"])
    assert result.assigned_to == people["manager"]
    assert result.last_human_activity_at is not None
    assert ConversationEvent.objects.filter(conversation=conv, kind="transferred").exists()
    with pytest.raises(svc.ConversationConflict):
        svc.transfer(conv.pk, people["manager"])  # já é o responsável


def test_transfer_requires_human_state(conv, people):
    with pytest.raises(svc.ConversationConflict) as exc:
        svc.transfer(conv.pk, people["manager"])
    assert exc.value.detail == "Esta conversa mudou de estado. Atualize a página."


def test_close_and_return_permissions(conv, people):
    svc.assume(conv.pk, people["manager"])
    with pytest.raises(PermissionError):
        svc.close(conv.pk, people["attendant"])
    with pytest.raises(PermissionError):
        svc.return_to_automation(conv.pk, people["attendant"])
    closed = svc.close(conv.pk, people["admin"])
    assert closed.status == S.CLOSED and closed.assigned_to is None

    svc.assume(conv.pk, people["attendant"])
    assert svc.close(conv.pk, people["attendant"]).status == S.CLOSED  # o próprio responsável

    svc.assume(conv.pk, people["attendant"])
    assert svc.return_to_automation(conv.pk, people["attendant"]).status == S.AUTOMATION


def test_return_from_waiting_only_admin_or_manager(conv, people):
    Conversation.objects.filter(pk=conv.pk).update(status=S.WAITING_HUMAN)
    with pytest.raises(PermissionError):
        svc.return_to_automation(conv.pk, people["attendant"])
    assert svc.return_to_automation(conv.pk, people["manager"]).status == S.AUTOMATION


def test_close_and_return_state_conflict(conv, people):
    for fn in (svc.close, svc.return_to_automation):
        with pytest.raises(svc.ConversationConflict) as exc:
            fn(conv.pk, people["manager"])  # automation
        assert exc.value.detail == "Esta conversa mudou de estado. Atualize a página."


def test_transitions_record_event_and_audit_without_content(conv, people):
    svc.route_inbound(conv, inbound(conv))
    svc.assume(conv.pk, people["attendant"])
    svc.close(conv.pk, people["attendant"])
    kinds = list(ConversationEvent.objects.order_by("id").values_list("kind", flat=True))
    assert kinds == ["handoff", "assigned", "closed"]
    audits = AuditEvent.objects.filter(action__startswith="conversation.").order_by("id")
    assert [a.action for a in audits] == ["conversation.handoff", "conversation.assigned",
                                          "conversation.closed"]
    for a in audits:
        assert a.target_type == "conversation" and a.target_id == str(conv.pk)
        assert set(a.metadata) <= {"from_status", "to_status", "reason_code"}
        assert "segredo-do-cliente" not in str(a.metadata)
    assert audits[1].actor == people["attendant"]


@pytest.mark.parametrize("fn", ["transfer", "close", "return_to_automation"])
def test_foreign_tenant_not_found_for_every_transition(conv, people, fn):
    svc.assume(conv.pk, people["admin"])
    for user in (people["foreign_admin"],):
        with pytest.raises(Conversation.DoesNotExist):
            getattr(svc, fn)(conv.pk, user)


def test_transfer_by_foreign_non_manager_is_not_found(conv, people, tenants):
    from apps.identity.models import User
    foreign_attendant = User.objects.create_user(
        email="fa@example.com", password="Initial-password-123", restaurant=tenants[1],
        role=User.Role.ATTENDANT, is_active=True)
    with pytest.raises(Conversation.DoesNotExist):
        svc.transfer(conv.pk, foreign_attendant)


def test_audit_rows_for_transferred_and_returned(conv, people):
    svc.assume(conv.pk, people["attendant"])
    svc.transfer(conv.pk, people["manager"])
    svc.return_to_automation(conv.pk, people["manager"])
    actions = set(AuditEvent.objects.filter(action__startswith="conversation.")
                  .values_list("action", flat=True))
    assert {"conversation.transferred", "conversation.returned"} <= actions
    conv.refresh_from_db()
    assert conv.handoff_reason == ""
