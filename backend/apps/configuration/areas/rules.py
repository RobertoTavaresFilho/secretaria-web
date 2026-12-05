from rest_framework import serializers

from apps.configuration.areas.base import Area, register
from apps.configuration.models import ReservationRulesVersion
from apps.configuration.services.read import shortest_published_period_minutes

# Field -> label used in "Preencha <rótulo>." (order is the order of the form).
LABELS = {
    "total_capacity": "capacidade total",
    "max_reservations_per_slot": "limite de reservas por horário",
    "slot_interval_minutes": "intervalo entre horários",
    "booking_window_minutes": "janela após a abertura",
    "late_tolerance_minutes": "tolerância de atraso",
}
FIELDS = tuple(LABELS)
MAX_VALUE = 2_147_483_647  # PositiveIntegerField upper bound


def rule_field():
    return serializers.IntegerField(min_value=0, max_value=MAX_VALUE, allow_null=True,
                                    default=None)


class ReservationRulesSerializer(serializers.Serializer):
    total_capacity = rule_field()
    max_reservations_per_slot = rule_field()
    slot_interval_minutes = rule_field()
    booking_window_minutes = rule_field()
    late_tolerance_minutes = rule_field()


class ReservationRulesArea(Area):
    slug = "reservation-rules"
    version_model = ReservationRulesVersion
    content_serializer = ReservationRulesSerializer

    def serialize(self, version) -> dict:
        return {field: getattr(version, field) for field in FIELDS}

    def write(self, version, content: dict) -> None:
        for field in FIELDS:
            setattr(version, field, content.get(field))
        version.save(update_fields=FIELDS)

    def flatten(self, content: dict) -> dict[str, object]:
        return {field: content[field] for field in FIELDS if content.get(field) is not None}

    def warnings(self, version) -> list[str]:
        window = version.booking_window_minutes
        shortest = shortest_published_period_minutes(version.restaurant)
        if window and shortest is not None and window > shortest:
            return [f"A janela após a abertura ({window} min) é maior que o período de "
                    f"funcionamento mais curto ({shortest} min)."]
        return []

    def publish_errors(self, version) -> list[str]:
        return [f"Preencha {label}." for field, label in LABELS.items()
                if not getattr(version, field)]


register(ReservationRulesArea())
