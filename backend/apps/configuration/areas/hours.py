from django.db import transaction
from rest_framework import serializers

from apps.configuration.areas.base import Area, register
from apps.configuration.models import (
    DateException,
    ExceptionPeriod,
    HoursVersion,
    WeeklyPeriod,
)

TIME_FORMAT = "%H:%M"


def time_field():
    return serializers.TimeField(format=TIME_FORMAT, input_formats=[TIME_FORMAT])


WEEKDAY_NAMES = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")
CLOSES_BEFORE_OPENS = ("o fechamento deve ser depois da abertura. Períodos que passam da "
                       "meia-noite não são aceitos; use 23:59 como fechamento.")
OVERLAP = "os períodos não podem se sobrepor."


def period_error(periods: list[dict]) -> str | None:
    """Each period closes after it opens and none overlap (touching ones are fine)."""
    if any(period["closes_at"] <= period["opens_at"] for period in periods):
        return CLOSES_BEFORE_OPENS
    ordered = sorted(periods, key=lambda p: p["opens_at"])
    for before, after in zip(ordered, ordered[1:], strict=False):
        if after["opens_at"] < before["closes_at"]:
            return OVERLAP
    return None


class PeriodSerializer(serializers.Serializer):
    opens_at = time_field()
    closes_at = time_field()


class WeeklyPeriodSerializer(PeriodSerializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)


class DateExceptionSerializer(serializers.Serializer):
    date = serializers.DateField()
    closed = serializers.BooleanField()
    note = serializers.CharField(max_length=120, allow_blank=True, default="")
    periods = PeriodSerializer(many=True, default=list)

    def validate(self, attrs):
        periods = attrs["periods"]
        if attrs["closed"] and periods:
            raise serializers.ValidationError(
                {"periods": "Um dia fechado não pode ter períodos de funcionamento."})
        if not attrs["closed"] and not periods:
            raise serializers.ValidationError(
                {"periods": "Informe ao menos um período ou marque o dia como fechado."})
        error = period_error(periods)
        if error:
            raise serializers.ValidationError({"periods": f"{attrs['date']:%d/%m/%Y}: {error}"})
        return attrs


class HoursSerializer(serializers.Serializer):
    weekly = WeeklyPeriodSerializer(many=True, default=list)
    exceptions = DateExceptionSerializer(many=True, default=list)

    def validate_weekly(self, weekly):
        # Errors go under "weekly" (a list of messages), each naming its weekday.
        errors = []
        for weekday in sorted({period["weekday"] for period in weekly}):
            error = period_error([p for p in weekly if p["weekday"] == weekday])
            if error:
                errors.append(f"{WEEKDAY_NAMES[weekday]}: {error}")
        if errors:
            raise serializers.ValidationError(errors)
        return weekly

    def validate_exceptions(self, exceptions):
        dates = [exception["date"] for exception in exceptions]
        if len(dates) != len(set(dates)):
            raise serializers.ValidationError("Há datas de exceção repetidas.")
        return exceptions


def _fmt(value) -> str:
    return value.strftime(TIME_FORMAT)


class HoursArea(Area):
    slug = "hours"
    version_model = HoursVersion
    content_serializer = HoursSerializer

    def serialize(self, version) -> dict:
        weekly = version.weekly_periods.order_by("weekday", "opens_at")
        exceptions = version.exceptions.prefetch_related("periods").order_by("date")
        return {
            "weekly": [{"weekday": p.weekday, "opens_at": _fmt(p.opens_at),
                        "closes_at": _fmt(p.closes_at)} for p in weekly],
            "exceptions": [{
                "date": e.date.isoformat(),
                "closed": e.closed,
                "note": e.note,
                "periods": [{"opens_at": _fmt(p.opens_at), "closes_at": _fmt(p.closes_at)}
                            for p in sorted(e.periods.all(), key=lambda p: p.opens_at)],
            } for e in exceptions],
        }

    @transaction.atomic
    def write(self, version, content: dict) -> None:
        version.weekly_periods.all().delete()
        version.exceptions.all().delete()
        WeeklyPeriod.objects.bulk_create(
            WeeklyPeriod(version=version, **period) for period in content.get("weekly", []))
        for item in content.get("exceptions", []):
            exception = DateException.objects.create(
                version=version, date=item["date"], closed=item["closed"],
                note=item.get("note", ""))
            ExceptionPeriod.objects.bulk_create(
                ExceptionPeriod(exception=exception, **period)
                for period in item.get("periods", []))

    def flatten(self, content: dict) -> dict[str, object]:
        flat: dict[str, object] = {}
        for period in content["weekly"]:
            flat.setdefault(f"weekly:{period['weekday']}", []).append(
                (period["opens_at"], period["closes_at"]))
        for key in flat:
            flat[key].sort()
        for exception in content["exceptions"]:
            periods = sorted((p["opens_at"], p["closes_at"]) for p in exception["periods"])
            flat[f"exception:{exception['date']}"] = (
                exception["closed"], periods, exception.get("note", ""))
        return flat


register(HoursArea())
