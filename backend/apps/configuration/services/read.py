"""Read contract of the published configuration, consumed by other epics."""
from dataclasses import dataclass
from datetime import date, time, timedelta
from functools import lru_cache
from typing import Literal, NamedTuple

import holidays
from dateutil.easter import easter

from apps.configuration.areas.base import get_area
from apps.configuration.models import ExceptionPeriod
from apps.configuration.services import versioning

HolidayKind = Literal["feriado", "ponto facultativo"]


class Holiday(NamedTuple):
    name: str
    kind: HolidayKind


@dataclass(frozen=True)
class EffectiveDay:
    date: date
    periods: tuple[tuple[time, time], ...]
    source: Literal["weekly", "exception"]
    holiday: str | None  # name of the national holiday or ponto facultativo on this date
    holiday_kind: HolidayKind | None
    timezone: str  # restaurant's IANA time zone; the periods are wall-clock times in it


# Of the package's "optional" category only Carnaval (Monday and Tuesday), Quarta-feira de
# Cinzas and Corpus Christi are kept, as "ponto facultativo". They are picked by their date
# relative to Easter rather than by the package's (translated, changeable) names; the other
# optional entries (Dia do Servidor Público, 24/12, 31/12) fall outside these offsets.
OPTIONAL_EASTER_OFFSETS = (-48, -47, -46, 60)


@lru_cache(maxsize=32)
def _holidays_for(year: int) -> dict[date, Holiday]:
    found = {day: Holiday(name, "feriado") for day, name in
             holidays.country_holidays("BR", years=year, language="pt_BR").items()}
    optional = holidays.country_holidays("BR", years=year, language="pt_BR",
                                         categories=(holidays.OPTIONAL,))
    for offset in OPTIONAL_EASTER_OFFSETS:
        day = easter(year) + timedelta(days=offset)
        if day in optional and day not in found:
            found[day] = Holiday(optional[day], "ponto facultativo")
    return dict(sorted(found.items()))


def national_holidays(year: int) -> dict[date, Holiday]:
    """National holidays ("feriado") and selected pontos facultativos of one year, by date."""
    return dict(_holidays_for(year))


def effective_hours(restaurant, day: date) -> EffectiveDay | None:
    """Hours for one date in the published version: an exception wins over the weekly week."""
    version = versioning.published_version(get_area("hours"), restaurant)
    if version is None:
        return None
    holiday = _holidays_for(day.year).get(day)
    marks = {"holiday": holiday.name if holiday else None,
             "holiday_kind": holiday.kind if holiday else None,
             "timezone": restaurant.timezone}
    exception = version.exceptions.filter(date=day).first()
    if exception is not None:
        periods = tuple(sorted((p.opens_at, p.closes_at) for p in exception.periods.all()))
        return EffectiveDay(day, periods, "exception", **marks)
    periods = tuple(sorted(
        (p.opens_at, p.closes_at) for p in version.weekly_periods.filter(weekday=day.weekday())))
    return EffectiveDay(day, periods, "weekly", **marks)


def _minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def shortest_published_period_minutes(restaurant) -> int | None:
    """Length of the shortest opening period in the published hours (weekly and exceptions)."""
    version = versioning.published_version(get_area("hours"), restaurant)
    if version is None:
        return None
    periods = [*version.weekly_periods.all(),
               *ExceptionPeriod.objects.filter(exception__version=version)]
    lengths = [_minutes(p.closes_at) - _minutes(p.opens_at) for p in periods]
    return min(lengths) if lengths else None


def published_reservation_rules(restaurant) -> dict | None:
    area = get_area("reservation-rules")
    version = versioning.published_version(area, restaurant)
    return area.serialize(version) if version is not None else None


def reservations_enabled(restaurant) -> bool:
    return (versioning.published_version(get_area("hours"), restaurant) is not None
            and published_reservation_rules(restaurant) is not None)


def published_menu(restaurant) -> list[dict] | None:
    """Published categories with items; an item without price is included in the rodízio."""
    area = get_area("menu")
    version = versioning.published_version(area, restaurant)
    if version is None:
        return None
    categories = area.serialize_published(version)["categories"]
    for category in categories:
        for item in category["items"]:
            item["included_in_rodizio"] = item["price_cents"] is None
            del item["position"]
    return categories


def published_knowledge(restaurant) -> dict | None:
    area = get_area("knowledge")
    version = versioning.published_version(area, restaurant)
    return area.serialize_published(version) if version is not None else None
