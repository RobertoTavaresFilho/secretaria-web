"""Reservation writes. Every mutation runs in a transaction that locks the day first.

Lock order is always: reservation days (ascending date), then the reservation row. That
keeps concurrent writers from deadlocking and makes the capacity check race-free.
"""
import dataclasses
import datetime as dt
import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.identity.models import User
from apps.reservations import availability
from apps.reservations.availability import FORCEABLE, Violation
from apps.reservations.models import Reservation, ReservationDay, ReservationEvent

Status = Reservation.Status
Kind = ReservationEvent.Kind

PENDING_ALLOWED = frozenset({"slot_full", "over_capacity", "large_group"})
EDITABLE = (Status.PENDING, Status.CONFIRMED, Status.PRESENCE_CONFIRMED,
            Status.PRESENCE_UNCONFIRMED)
CANCELLABLE = EDITABLE
COMPLETABLE = (Status.CONFIRMED, Status.PRESENCE_CONFIRMED, Status.PRESENCE_UNCONFIRMED)
STALE_MESSAGE = "Esta reserva mudou de estado. Atualize a página."
FORCE_DENIED = "Só administrador ou gerente pode confirmar fora das regras."
LARGE_GROUP_RANGE = (9, 10)


class ReservationInvalid(ValueError):
    """Input or business-rule error with a pt-BR message that carries no user data."""


class ReservationRejected(Exception):
    def __init__(self, violations: list[Violation]):
        self.violations = violations
        self.detail = violations[0].message
        super().__init__(self.detail)


class ReservationConflict(Exception):
    def __init__(self, detail: str = STALE_MESSAGE):
        self.detail = detail
        super().__init__(detail)


@dataclass
class ReservationInput:
    customer_name: str
    contact_phone: str
    date: dt.date
    time: dt.time
    party_size: int
    notes: str = ""

    def clean(self) -> "ReservationInput":
        name = (self.customer_name or "").strip()
        if not name:
            raise ReservationInvalid("Informe o nome do cliente.")
        if len(name) > 120:
            raise ReservationInvalid("O nome do cliente pode ter no máximo 120 caracteres.")
        phone = re.sub(r"\D", "", self.contact_phone or "")
        if not 10 <= len(phone) <= 13:
            raise ReservationInvalid("Informe um telefone com DDD, de 10 a 13 dígitos.")
        try:
            size = int(self.party_size)
        except (TypeError, ValueError):
            raise ReservationInvalid("Informe a quantidade de pessoas.") from None
        if not 1 <= size <= 100:
            raise ReservationInvalid("O número de pessoas deve estar entre 1 e 100.")
        notes = (self.notes or "").strip()
        if len(notes) > 500:
            raise ReservationInvalid("A observação pode ter no máximo 500 caracteres.")
        at = self.time.replace(second=0, microsecond=0)
        return dataclasses.replace(self, customer_name=name, contact_phone=phone,
                                   party_size=size, notes=notes, time=at)


# helpers ------------------------------------------------------------------------------

def _now(now):
    return now or timezone.now()


def _privileged(actor) -> bool:
    return actor is not None and actor.role in (User.Role.ADMIN, User.Role.MANAGER)


def _require_privileged(actor):
    if not _privileged(actor):
        raise PermissionError(FORCE_DENIED)


def _lock_days(restaurant, days):
    for day in sorted(set(days)):
        ReservationDay.objects.get_or_create(restaurant=restaurant, date=day)
        ReservationDay.objects.select_for_update().get(restaurant=restaurant, date=day)


def _lock_reservation(reservation_id, restaurant) -> Reservation:
    return Reservation.objects.select_for_update().get(pk=reservation_id,
                                                       restaurant=restaurant)


def _peek_date(reservation_id, restaurant) -> dt.date:
    found = Reservation.objects.filter(pk=reservation_id, restaurant=restaurant).values_list(
        "date", flat=True).first()
    if found is None:
        raise Reservation.DoesNotExist()
    return found


def _alert_for(status, party_size) -> bool:
    return status in Reservation.OCCUPYING and LARGE_GROUP_RANGE[0] <= party_size <= \
        LARGE_GROUP_RANGE[1]


def _audit(actor, restaurant, reservation, kind, from_status, to_status, extra=None):
    metadata = {"from_status": from_status, "to_status": to_status, **(extra or {})}
    record_event(actor=actor, tenant=restaurant, action=f"reservation.{kind}",
                 target_type="reservation", target_id=reservation.pk, metadata=metadata)


def _event(actor, restaurant, reservation, kind, from_status, to_status, changes=None,
           forced_reasons=None):
    ReservationEvent.objects.create(
        restaurant=restaurant, reservation=reservation, actor=actor, kind=kind,
        from_status=from_status, to_status=to_status, changes=changes or {})
    _audit(actor, restaurant, reservation, kind, from_status, to_status,
           {"forced_reasons": forced_reasons} if forced_reasons else None)


def _split(violations):
    hard = [v for v in violations if v.code not in FORCEABLE]
    return hard, [v for v in violations if v.code in FORCEABLE]


def _decide(violations, *, force, to_pending, actor, staying_pending=False):
    """Return (status or None for 'keep', forced, reasons) or raise ReservationRejected."""
    if not violations:
        return None, False, []
    hard, soft = _split(violations)
    if hard:
        raise ReservationRejected(violations)
    codes = {v.code for v in soft}
    if staying_pending:
        # A pending request does not consume capacity; schedule problems still need force.
        codes -= PENDING_ALLOWED
        if not codes:
            return None, False, []
    elif to_pending and codes <= PENDING_ALLOWED:
        return Status.PENDING, False, []
    if force:
        _require_privileged(actor)
        return None, True, [v.code for v in soft]
    raise ReservationRejected(violations)


# create -------------------------------------------------------------------------------

def create(restaurant, data: ReservationInput, *, actor, source="panel", force=False,
           to_pending=False, now=None) -> Reservation:
    data = data.clean()
    if force:
        _require_privileged(actor)
    now = _now(now)
    with transaction.atomic():
        _lock_days(restaurant, [data.date])
        violations = availability.check(restaurant, day=data.date, at=data.time,
                                        party_size=data.party_size, now=now)
        status_override, forced, reasons = _decide(violations, force=force,
                                                   to_pending=to_pending, actor=actor)
        status = status_override or Status.CONFIRMED
        reservation = Reservation.objects.create(
            restaurant=restaurant, customer_name=data.customer_name,
            contact_phone=data.contact_phone, date=data.date, time=data.time,
            party_size=data.party_size, notes=data.notes, source=source, status=status,
            forced=forced, forced_reasons=reasons,
            large_group_alert=_alert_for(status, data.party_size), created_by=actor)
        _event(actor, restaurant, reservation, Kind.CREATED, "", status)
        if forced:
            _event(actor, restaurant, reservation, Kind.FORCED, status, status,
                   forced_reasons=reasons)
    return reservation


# update -------------------------------------------------------------------------------

def update(reservation_id, restaurant, data: ReservationInput, *, actor, force=False,
           to_pending=False, now=None) -> Reservation:
    data = data.clean()
    if force:
        _require_privileged(actor)
    now = _now(now)
    with transaction.atomic():
        old_date = _peek_date(reservation_id, restaurant)
        _lock_days(restaurant, [old_date, data.date])
        reservation = _lock_reservation(reservation_id, restaurant)
        if reservation.date != old_date or reservation.status not in EDITABLE:
            raise ReservationConflict()
        from_status = reservation.status

        changes = {}
        for field in ("date", "time", "party_size"):
            before, after = getattr(reservation, field), getattr(data, field)
            if before != after:
                changes[field] = [_plain(before), _plain(after)]
        changed_fields = [f for f in ("customer_name", "contact_phone", "notes")
                          if getattr(reservation, f) != getattr(data, f)]

        status, forced, reasons = from_status, reservation.forced, reservation.forced_reasons
        newly_forced = False
        if changes:
            violations = availability.check(
                restaurant, day=data.date, at=data.time, party_size=data.party_size, now=now,
                exclude_id=reservation.pk)
            override, forced, reasons = _decide(
                violations, force=force, to_pending=to_pending, actor=actor,
                staying_pending=from_status == Status.PENDING)
            if override:
                status = override
            newly_forced = forced
        if status == Status.PENDING:
            forced, reasons, newly_forced = False, [], False

        alert_before = reservation.large_group_alert
        alert = _alert_for(status, data.party_size)
        reservation.large_group_alert = alert
        if not alert:
            reservation.large_group_seen_at = None
            reservation.seen_by = None
        elif not alert_before:
            reservation.large_group_seen_at = None
            reservation.seen_by = None

        for field in ("customer_name", "contact_phone", "date", "time", "party_size",
                      "notes"):
            setattr(reservation, field, getattr(data, field))
        reservation.status, reservation.forced, reservation.forced_reasons = (
            status, forced, reasons)
        reservation.save()

        if changes or changed_fields or status != from_status:
            payload = dict(changes)
            if changed_fields:
                payload["changed_fields"] = changed_fields
            _event(actor, restaurant, reservation, Kind.UPDATED, from_status, status, payload)
        if newly_forced:
            _event(actor, restaurant, reservation, Kind.FORCED, from_status, status,
                   forced_reasons=reasons)
    return reservation


def _plain(value):
    if isinstance(value, dt.time):
        return value.strftime("%H:%M")
    if isinstance(value, dt.date):
        return value.isoformat()
    return value


# transitions --------------------------------------------------------------------------

def approve(reservation_id, restaurant, *, actor, force=False, now=None) -> Reservation:
    _require_privileged(actor)
    now = _now(now)
    with transaction.atomic():
        day = _peek_date(reservation_id, restaurant)
        _lock_days(restaurant, [day])
        reservation = _lock_reservation(reservation_id, restaurant)
        if reservation.status != Status.PENDING or reservation.date != day:
            raise ReservationConflict()
        violations = availability.check(
            restaurant, day=day, at=reservation.time, party_size=reservation.party_size,
            now=now, exclude_id=reservation.pk)
        _, forced, reasons = _decide(violations, force=force, to_pending=False, actor=actor)
        reservation.status = Status.CONFIRMED
        reservation.forced, reservation.forced_reasons = forced, reasons
        reservation.large_group_alert = _alert_for(Status.CONFIRMED, reservation.party_size)
        reservation.large_group_seen_at = None
        reservation.seen_by = None
        reservation.save()
        _event(actor, restaurant, reservation, Kind.APPROVED, Status.PENDING,
               Status.CONFIRMED)
        if forced:
            _event(actor, restaurant, reservation, Kind.FORCED, Status.PENDING,
                   Status.CONFIRMED, forced_reasons=reasons)
    return reservation


def _simple(reservation_id, restaurant, *, actor, allowed, target, kind, guard=None):
    with transaction.atomic():
        reservation = _lock_reservation(reservation_id, restaurant)
        if reservation.status not in allowed:
            raise ReservationConflict()
        if guard:
            guard(reservation)
        from_status = reservation.status
        reservation.status = target
        reservation.save(update_fields=["status", "updated_at"])
        _event(actor, restaurant, reservation, kind, from_status, target)
    return reservation


def decline(reservation_id, restaurant, *, actor, now=None) -> Reservation:
    _require_privileged(actor)
    return _simple(reservation_id, restaurant, actor=actor, allowed=(Status.PENDING,),
                   target=Status.DECLINED, kind=Kind.DECLINED)


def cancel(reservation_id, restaurant, *, actor, now=None) -> Reservation:
    with transaction.atomic():
        reservation = _lock_reservation(reservation_id, restaurant)
        if reservation.status == Status.CANCELLED:
            return reservation
    return _simple(reservation_id, restaurant, actor=actor, allowed=CANCELLABLE,
                   target=Status.CANCELLED, kind=Kind.CANCELLED)


def complete(reservation_id, restaurant, *, actor, now=None) -> Reservation:
    today = _now(now).astimezone(ZoneInfo(restaurant.timezone)).date()

    def guard(reservation):
        if reservation.status == Status.EXPIRED:
            if today != reservation.date:
                raise ReservationInvalid(
                    "Só é possível corrigir uma reserva encerrada no próprio dia.")
        elif today < reservation.date:
            raise ReservationInvalid("Só é possível concluir a partir do dia da reserva.")

    return _simple(reservation_id, restaurant, actor=actor,
                   allowed=(*COMPLETABLE, Status.EXPIRED), target=Status.COMPLETED,
                   kind=Kind.COMPLETED, guard=guard)


def mark_large_group_seen(reservation_id, restaurant, *, actor, now=None) -> Reservation:
    _require_privileged(actor)
    with transaction.atomic():
        reservation = _lock_reservation(reservation_id, restaurant)
        if not reservation.large_group_alert:
            raise ReservationConflict()
        if reservation.large_group_seen_at is None:
            reservation.large_group_seen_at = _now(now)
            reservation.seen_by = actor
            reservation.save(update_fields=["large_group_seen_at", "seen_by", "updated_at"])
            _event(actor, restaurant, reservation, Kind.ALERT_SEEN, reservation.status,
                   reservation.status)
    return reservation


def duplicate_warning(restaurant, contact_phone, day, exclude_id=None) -> str | None:
    phone = re.sub(r"\D", "", contact_phone or "")
    found = Reservation.objects.filter(
        restaurant=restaurant, contact_phone=phone, date=day,
        status__in=[Status.PENDING, *Reservation.OCCUPYING]).order_by("time")
    if exclude_id is not None:
        found = found.exclude(pk=exclude_id)
    first = found.first()
    if first is None:
        return None
    return f"Este telefone já tem uma reserva neste dia às {first.time.strftime('%H:%M')}."


def expire(reservation_id, restaurant, *, from_status, date, time) -> bool:
    """System transition to expired, conditional on the status, date and time the sweep read."""
    with transaction.atomic():
        changed = Reservation.objects.filter(
            pk=reservation_id, restaurant=restaurant, status=from_status, date=date,
            time=time,
        ).update(status=Status.EXPIRED, updated_at=timezone.now())
        if not changed:
            return False
        reservation = Reservation.objects.get(pk=reservation_id)
        _event(None, restaurant, reservation, Kind.EXPIRED, from_status, Status.EXPIRED)
    return True
