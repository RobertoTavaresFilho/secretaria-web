from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from apps.audit.models import AuditEvent
from apps.reservations import services as svc
from apps.reservations.models import Reservation, ReservationEvent
from apps.reservations.tests.factories import make_reservation

DAY = date(2026, 12, 14)  # a Monday
TZ = ZoneInfo("America/Sao_Paulo")
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=TZ)


def data(**over):
    base = dict(customer_name="Maria Silva", contact_phone="(11) 98765-4321", date=DAY,
                time=time(12, 15), party_size=4, notes="Janela")
    return svc.ReservationInput(**{**base, **over})


def make(restaurant, actor, **over):
    return svc.create(restaurant, data(**over), actor=actor, now=NOW)


def test_create_confirms_and_records_event_and_audit_without_pii(restaurant, people):
    r = make(restaurant, people["attendant"])
    assert r.status == "confirmed" and r.contact_phone == "11987654321"
    assert not r.forced and r.created_by == people["attendant"]
    event = ReservationEvent.objects.get(reservation=r)
    assert (event.kind, event.from_status, event.to_status) == ("created", "", "confirmed")
    audit = AuditEvent.objects.get(action="reservation.created")
    assert audit.target_type == "reservation" and audit.target_id == str(r.pk)
    assert audit.metadata == {"from_status": "", "to_status": "confirmed"}
    blob = str(audit.metadata) + str(event.changes)
    assert "Maria" not in blob and "98765" not in blob and "Janela" not in blob


@pytest.mark.parametrize("size,alert", [(8, False), (9, True), (10, True)])
def test_create_large_group_alert_for_9_and_10(restaurant, people, size, alert):
    assert make(restaurant, people["admin"], party_size=size).large_group_alert is alert


def test_create_rejected_lists_violations(restaurant, people):
    with pytest.raises(svc.ReservationRejected) as exc:
        make(restaurant, people["admin"], time=time(12, 10), party_size=11)
    assert {v.code for v in exc.value.violations} == {"off_grid", "large_group"}
    assert exc.value.detail == exc.value.violations[0].message
    assert Reservation.objects.count() == 0


def test_create_to_pending_only_for_slot_full_or_large_group(restaurant, people):
    r = svc.create(restaurant, data(party_size=11), actor=people["attendant"],
                   to_pending=True, now=NOW)
    assert r.status == "pending" and not r.forced and not r.large_group_alert
    with pytest.raises(svc.ReservationRejected):
        svc.create(restaurant, data(time=time(12, 0)), actor=people["attendant"],
                   to_pending=True, now=datetime(2026, 12, 14, 11, 30, tzinfo=TZ))
    ok = svc.create(restaurant, data(party_size=2), actor=people["attendant"],
                    to_pending=True, now=NOW)
    assert ok.status == "confirmed"


def test_force_by_manager_records_reasons(restaurant, people):
    r = svc.create(restaurant, data(party_size=11), actor=people["manager"], force=True,
                   now=NOW)
    assert r.status == "confirmed" and r.forced and r.forced_reasons == ["large_group"]
    assert set(r.events.values_list("kind", flat=True)) == {"created", "forced"}
    audit = AuditEvent.objects.get(action="reservation.forced")
    assert audit.metadata["forced_reasons"] == ["large_group"]


def test_force_by_attendant_permission_error(restaurant, people):
    with pytest.raises(PermissionError):
        svc.create(restaurant, data(party_size=11), actor=people["attendant"], force=True,
                   now=NOW)
    assert Reservation.objects.count() == 0


def test_force_cannot_override_closed_or_past(restaurant, people):
    with pytest.raises(svc.ReservationRejected) as exc:
        svc.create(restaurant, data(time=time(16, 0)), actor=people["admin"], force=True,
                   now=NOW)
    assert exc.value.violations[0].code == "closed"
    with pytest.raises(svc.ReservationRejected) as exc:
        svc.create(restaurant, data(), actor=people["admin"], force=True,
                   now=datetime(2026, 12, 14, 13, 0, tzinfo=TZ))
    assert exc.value.violations[0].code == "in_past"


def test_update_violation_leaves_original_untouched(restaurant, people):
    r = make(restaurant, people["admin"])
    with pytest.raises(svc.ReservationRejected):
        svc.update(r.pk, restaurant, data(party_size=11), actor=people["admin"], now=NOW)
    r.refresh_from_db()
    assert r.party_size == 4 and r.events.count() == 1


def test_update_name_only_skips_rules(restaurant, people):
    r = make(restaurant, people["admin"])
    for hour in (12, 12, 12):
        make_reservation(restaurant, DAY, time(hour, 15))
    make_reservation(restaurant, DAY, time(12, 15), party_size=30)
    updated = svc.update(r.pk, restaurant, data(customer_name="Outra Pessoa"),
                         actor=people["attendant"], now=NOW)
    assert updated.customer_name == "Outra Pessoa" and not updated.forced


def test_update_reforce_and_clear_forced_flags(restaurant, people):
    r = svc.create(restaurant, data(party_size=11), actor=people["manager"], force=True,
                   now=NOW)
    again = svc.update(r.pk, restaurant, data(party_size=12), actor=people["manager"],
                       force=True, now=NOW)
    assert again.forced and again.forced_reasons == ["large_group"]
    cleared = svc.update(r.pk, restaurant, data(party_size=4), actor=people["manager"],
                         now=NOW)
    assert not cleared.forced and cleared.forced_reasons == []


def test_update_to_more_than_10_requires_to_pending_or_force(restaurant, people):
    r = make(restaurant, people["attendant"])
    with pytest.raises(svc.ReservationRejected):
        svc.update(r.pk, restaurant, data(party_size=12), actor=people["attendant"], now=NOW)
    pending = svc.update(r.pk, restaurant, data(party_size=12), actor=people["attendant"],
                         to_pending=True, now=NOW)
    assert pending.status == "pending" and not pending.large_group_alert


def test_update_nine_sets_alert_and_below_clears(restaurant, people):
    r = make(restaurant, people["admin"])
    r = svc.update(r.pk, restaurant, data(party_size=9), actor=people["admin"], now=NOW)
    assert r.large_group_alert
    r = svc.update(r.pk, restaurant, data(party_size=3), actor=people["admin"], now=NOW)
    assert not r.large_group_alert


def test_update_changes_never_include_name_phone_notes(restaurant, people):
    r = make(restaurant, people["admin"])
    svc.update(r.pk, restaurant,
               data(customer_name="Novo", contact_phone="11911112222", notes="x",
                    party_size=5, time=time(12, 30)), actor=people["admin"], now=NOW)
    event = r.events.get(kind="updated")
    assert event.changes == {"time": ["12:15", "12:30"], "party_size": [4, 5],
                             "changed_fields": ["customer_name", "contact_phone", "notes"]}
    assert "Novo" not in str(event.changes) and "11911112222" not in str(event.changes)


def test_update_rejects_terminal_status(restaurant, people):
    r = make_reservation(restaurant, DAY, time(12, 15), status="cancelled")
    with pytest.raises(svc.ReservationConflict):
        svc.update(r.pk, restaurant, data(), actor=people["admin"], now=NOW)


def pending(restaurant, people, **over):
    return svc.create(restaurant, data(party_size=11, **over), actor=people["attendant"],
                      to_pending=True, now=NOW)


def test_approve_revalidates_and_keeps_pending_on_conflict(restaurant, people):
    r = pending(restaurant, people)
    with pytest.raises(svc.ReservationRejected):
        svc.approve(r.pk, restaurant, actor=people["manager"], now=NOW)
    r.refresh_from_db()
    assert r.status == "pending"
    approved = svc.approve(r.pk, restaurant, actor=people["manager"], force=True, now=NOW)
    assert approved.status == "confirmed" and approved.forced
    with pytest.raises(svc.ReservationConflict):
        svc.approve(r.pk, restaurant, actor=people["manager"], force=True, now=NOW)
    with pytest.raises(PermissionError):
        svc.approve(r.pk, restaurant, actor=people["attendant"], now=NOW)


def test_approve_past_pending_refused_even_forced(restaurant, people):
    r = pending(restaurant, people)
    with pytest.raises(svc.ReservationRejected) as exc:
        svc.approve(r.pk, restaurant, actor=people["admin"], force=True,
                    now=datetime(2026, 12, 14, 13, 0, tzinfo=TZ))
    assert exc.value.violations[0].code == "in_past"
    r.refresh_from_db()
    assert r.status == "pending"


def test_decline_only_admin_manager(restaurant, people):
    r = pending(restaurant, people)
    with pytest.raises(PermissionError):
        svc.decline(r.pk, restaurant, actor=people["attendant"])
    assert svc.decline(r.pk, restaurant, actor=people["admin"]).status == "declined"
    with pytest.raises(svc.ReservationConflict):
        svc.decline(r.pk, restaurant, actor=people["admin"])


def test_cancel_idempotent_no_second_event(restaurant, people):
    r = make(restaurant, people["admin"])
    svc.cancel(r.pk, restaurant, actor=people["attendant"])
    svc.cancel(r.pk, restaurant, actor=people["attendant"])
    assert r.events.filter(kind="cancelled").count() == 1
    done = make_reservation(restaurant, DAY, time(12, 15), status="completed")
    with pytest.raises(svc.ReservationConflict):
        svc.cancel(done.pk, restaurant, actor=people["admin"])


def test_complete_rules_and_expired_correction_same_day_only(restaurant, people):
    r = make(restaurant, people["admin"])
    with pytest.raises(ValueError, match="Só é possível concluir a partir do dia da reserva."):
        svc.complete(r.pk, restaurant, actor=people["admin"], now=NOW)
    on_day = datetime(2026, 12, 14, 20, 0, tzinfo=TZ)
    assert svc.complete(r.pk, restaurant, actor=people["admin"], now=on_day).status == \
        "completed"
    expired = make_reservation(restaurant, DAY, time(12, 15), status="expired")
    with pytest.raises(ValueError):
        svc.complete(expired.pk, restaurant, actor=people["admin"],
                     now=datetime(2026, 12, 15, 9, 0, tzinfo=TZ))
    assert svc.complete(expired.pk, restaurant, actor=people["admin"],
                        now=on_day).status == "completed"
    pend = pending(restaurant, people)
    with pytest.raises(svc.ReservationConflict):
        svc.complete(pend.pk, restaurant, actor=people["admin"], now=on_day)


def test_mark_large_group_seen(restaurant, people):
    r = make(restaurant, people["admin"], party_size=9)
    with pytest.raises(PermissionError):
        svc.mark_large_group_seen(r.pk, restaurant, actor=people["attendant"], now=NOW)
    seen = svc.mark_large_group_seen(r.pk, restaurant, actor=people["manager"], now=NOW)
    assert seen.large_group_seen_at == NOW and seen.seen_by == people["manager"]
    svc.mark_large_group_seen(r.pk, restaurant, actor=people["admin"], now=NOW)
    assert r.events.filter(kind="alert_seen").count() == 1
    other = make(restaurant, people["admin"], time=time(12, 30))
    with pytest.raises(svc.ReservationConflict):
        svc.mark_large_group_seen(other.pk, restaurant, actor=people["admin"])


def test_input_clean_normalizes_phone_and_rejects_invalid():
    assert data().clean().contact_phone == "11987654321"
    assert data(customer_name="  Ana  ").clean().customer_name == "Ana"
    for bad in (dict(contact_phone="987654321"), dict(customer_name="  "),
                dict(party_size=101), dict(party_size=0), dict(notes="x" * 501)):
        with pytest.raises(ValueError):
            data(**bad).clean()


def test_duplicate_warning(restaurant, people):
    r = make(restaurant, people["admin"])
    assert svc.duplicate_warning(restaurant, "(11) 98765-4321", DAY) == (
        "Este telefone já tem uma reserva neste dia às 12:15.")
    assert svc.duplicate_warning(restaurant, "11987654321", DAY, exclude_id=r.pk) is None
    assert svc.duplicate_warning(restaurant, "11987654321", date(2026, 12, 15)) is None


def test_update_to_pending_without_slot_change_keeps_confirmed(restaurant, people):
    r = make(restaurant, people["attendant"])
    same = svc.update(r.pk, restaurant, data(customer_name="Outro"),
                      actor=people["attendant"], to_pending=True, now=NOW)
    assert same.status == "confirmed"


def test_update_force_by_attendant_permission_error(restaurant, people):
    r = make(restaurant, people["attendant"])
    with pytest.raises(PermissionError):
        svc.update(r.pk, restaurant, data(party_size=11), actor=people["attendant"],
                   force=True, now=NOW)


def test_cross_tenant_reservation_raises_does_not_exist(restaurant, people):
    from apps.tenants.models import Restaurant
    other = Restaurant.objects.create(name="Outra", slug="outra")
    r = make(restaurant, people["admin"])
    admin = people["admin"]
    calls = [
        lambda: svc.update(r.pk, other, data(), actor=admin, now=NOW),
        lambda: svc.approve(r.pk, other, actor=admin, now=NOW),
        lambda: svc.decline(r.pk, other, actor=admin),
        lambda: svc.cancel(r.pk, other, actor=admin),
        lambda: svc.complete(r.pk, other, actor=admin, now=NOW),
        lambda: svc.mark_large_group_seen(r.pk, other, actor=admin),
    ]
    for call in calls:
        with pytest.raises(Reservation.DoesNotExist):
            call()


def _pending(restaurant, people, **over):
    return svc.create(restaurant, data(party_size=11, **over), actor=people["attendant"],
                      to_pending=True, now=NOW)


def test_to_pending_allows_over_capacity_but_not_too_soon(restaurant, people):
    from apps.configuration.models import ReservationRulesVersion
    ReservationRulesVersion.objects.filter(restaurant=restaurant).update(total_capacity=5)
    r = svc.create(restaurant, data(party_size=6), actor=people["attendant"],
                   to_pending=True, now=NOW)
    assert r.status == "pending"
    edit = make(restaurant, people["attendant"], time=time(19, 0), party_size=2)
    moved = svc.update(edit.pk, restaurant, data(time=time(19, 0), party_size=6),
                       actor=people["attendant"], to_pending=True, now=NOW)
    assert moved.status == "pending"
    soon = datetime(2026, 12, 14, 11, 30, tzinfo=TZ)
    with pytest.raises(svc.ReservationRejected):
        svc.create(restaurant, data(time=time(12, 0), party_size=6),
                   actor=people["attendant"], to_pending=True, now=soon)


def test_update_staying_pending_ignores_capacity_but_not_schedule(restaurant, people):
    r = _pending(restaurant, people)
    kept = svc.update(r.pk, restaurant, data(party_size=12, time=time(12, 30)),
                      actor=people["attendant"], now=NOW)
    assert kept.status == "pending"
    with pytest.raises(svc.ReservationRejected):
        svc.update(r.pk, restaurant, data(party_size=12, time=time(12, 10)),
                   actor=people["attendant"], now=NOW)
    with pytest.raises(svc.ReservationRejected):
        svc.update(r.pk, restaurant, data(time=time(16, 0)), actor=people["attendant"],
                   now=NOW)
    with pytest.raises(PermissionError):
        svc.update(r.pk, restaurant, data(time=time(12, 10)), actor=people["attendant"],
                   force=True, now=NOW)
    forced = svc.update(r.pk, restaurant, data(party_size=12, time=time(12, 10)),
                        actor=people["manager"], force=True, now=NOW)
    assert forced.status == "pending" and not forced.forced
    with pytest.raises(svc.ReservationRejected):
        svc.update(r.pk, restaurant, data(date=date(2026, 12, 15)),  # closed Tuesday
                   actor=people["manager"], force=True, now=NOW)
