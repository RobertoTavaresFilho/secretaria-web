"""Availability rules for reservations. Read-only: nothing here writes to the database."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Sum

from apps.configuration.services.read import effective_hours, published_reservation_rules
from apps.reservations.models import Reservation

DEFAULT_INTERVAL = 15
MIN_NOTICE_MINUTES = 60
LARGE_GROUP_ABOVE = 10
FORCEABLE = frozenset({"outside_window", "off_grid", "too_soon", "large_group", "slot_full",
                       "over_capacity"})


@dataclass(frozen=True)
class Violation:
    code: str
    message: str


@dataclass(frozen=True)
class Shift:
    opens_at: time
    closes_at: time
    window_end: time


def _minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def _at(minutes: int) -> time:
    return time(minutes // 60, minutes % 60)


def _hhmm(value: time) -> str:
    return value.strftime("%H:%M")


def rules_for(restaurant) -> dict | None:
    return published_reservation_rules(restaurant)


def interval_minutes(rules: dict) -> int:
    return rules.get("slot_interval_minutes") or DEFAULT_INTERVAL


def shifts(restaurant, day: date) -> list[Shift]:
    effective = effective_hours(restaurant, day)
    rules = rules_for(restaurant)
    if effective is None or rules is None:
        return []
    window = rules.get("booking_window_minutes")
    result = []
    for opens_at, closes_at in effective.periods:
        end = _minutes(closes_at)
        if window is not None:
            end = min(end, _minutes(opens_at) + window)
        result.append(Shift(opens_at, closes_at, _at(end)))
    return result


def shift_for(shifts_: list[Shift], at: time) -> Shift | None:
    return next((s for s in shifts_ if s.opens_at <= at < s.closes_at), None)


def _occupying(restaurant, day: date, exclude_id: int | None):
    queryset = Reservation.objects.filter(restaurant=restaurant, date=day,
                                          status__in=Reservation.OCCUPYING)
    return queryset.exclude(pk=exclude_id) if exclude_id is not None else queryset


def shift_people(restaurant, day: date, shift: Shift, exclude_id: int | None = None) -> int:
    total = _occupying(restaurant, day, exclude_id).filter(
        time__gte=shift.opens_at, time__lt=shift.closes_at
    ).aggregate(total=Sum("party_size"))["total"]
    return total or 0


def allowed_times(restaurant, day: date, now: datetime | None = None) -> list[dict]:
    """Grid times of the day; with `now`, only those still bookable (1 h notice)."""
    rules = rules_for(restaurant)
    if rules is None:
        return []
    interval = interval_minutes(rules)
    limit = rules.get("max_reservations_per_slot")
    capacity = rules.get("total_capacity")
    counts: dict[time, int] = {}
    for reserved_at in _occupying(restaurant, day, None).values_list("time", flat=True):
        key = reserved_at.replace(second=0, microsecond=0)
        counts[key] = counts.get(key, 0) + 1
    local_now = (now.astimezone(ZoneInfo(restaurant.timezone)).replace(tzinfo=None)
                 if now is not None else None)
    result = []
    for shift in shifts(restaurant, day):
        people = shift_people(restaurant, day, shift)
        minute = _minutes(shift.opens_at)
        while minute <= _minutes(shift.window_end) and minute < _minutes(shift.closes_at):
            slot = _at(minute)
            minute += interval
            if local_now is not None and (datetime.combine(day, slot) - local_now
                                          < timedelta(minutes=MIN_NOTICE_MINUTES)):
                continue
            result.append({"time": _hhmm(slot), "reservations": counts.get(slot, 0),
                           "limit": limit, "shift_people": people, "capacity": capacity})
    return result


def check(restaurant, *, day: date, at: time, party_size: int, now: datetime,
          exclude_id: int | None = None) -> list[Violation]:
    at = at.replace(second=0, microsecond=0)
    rules = rules_for(restaurant)
    if rules is None or effective_hours(restaurant, day) is None:
        return [Violation("no_rules", "As reservas ainda não estão configuradas: publique os "
                          "horários e as regras de reserva.")]
    local_now = now.astimezone(ZoneInfo(restaurant.timezone)).replace(tzinfo=None)
    start = datetime.combine(day, at)
    if start <= local_now:
        return [Violation("in_past", "Esta data e horário já passaram.")]
    shift = shift_for(shifts(restaurant, day), at)
    if shift is None:
        # The window never reaches past closing, so a time outside every opening period.
        return [Violation("closed", "O restaurante não abre neste horário.")]

    found = []
    if at > shift.window_end:
        found.append(Violation(
            "outside_window",
            f"O horário {_hhmm(at)} está fora da janela de reservas "
            f"({_hhmm(shift.opens_at)} às {_hhmm(shift.window_end)})."))
    interval = interval_minutes(rules)
    if (_minutes(at) - _minutes(shift.opens_at)) % interval:
        found.append(Violation(
            "off_grid", f"Os horários de reserva são de {interval} em {interval} minutos a "
                        f"partir de {_hhmm(shift.opens_at)}."))
    if start - local_now < timedelta(minutes=MIN_NOTICE_MINUTES):
        found.append(Violation("too_soon",
                               "Reservas precisam de pelo menos 1 hora de antecedência."))
    if party_size > LARGE_GROUP_ABOVE:
        found.append(Violation("large_group", "Grupos acima de 10 pessoas precisam de aprovação."))
    limit = rules.get("max_reservations_per_slot")
    if limit is not None:
        at_slot = _occupying(restaurant, day, exclude_id).filter(time=at).count()
        if at_slot >= limit:
            found.append(Violation("slot_full",
                                   f"O horário {_hhmm(at)} já tem o máximo de {limit} reservas."))
    capacity = rules.get("total_capacity")
    if capacity is not None:
        excess = shift_people(restaurant, day, shift, exclude_id) + party_size - capacity
        if excess > 0:
            found.append(Violation(
                "over_capacity",
                f"Não há mais vagas neste turno: passaria da capacidade em {excess} pessoas."))
    return found
