from django.db import models

from apps.configuration.models.base import AreaVersion, version_constraints


class ReservationRulesVersion(AreaVersion):
    total_capacity = models.PositiveIntegerField(null=True, blank=True)
    max_reservations_per_slot = models.PositiveIntegerField(null=True, blank=True)
    slot_interval_minutes = models.PositiveIntegerField(null=True, blank=True)
    booking_window_minutes = models.PositiveIntegerField(null=True, blank=True)
    late_tolerance_minutes = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = version_constraints("rules_version")
