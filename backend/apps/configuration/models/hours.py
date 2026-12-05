from django.db import models

from apps.configuration.models.base import AreaVersion, version_constraints


class HoursVersion(AreaVersion):
    class Meta:
        constraints = version_constraints("hours_version")


class WeeklyPeriod(models.Model):
    version = models.ForeignKey(HoursVersion, on_delete=models.CASCADE,
                                related_name="weekly_periods")
    weekday = models.PositiveSmallIntegerField()  # 0 = Monday
    opens_at = models.TimeField()
    closes_at = models.TimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(closes_at__gt=models.F("opens_at")),
                                   name="weekly_period_closes_after_opens"),
            models.CheckConstraint(condition=models.Q(weekday__gte=0, weekday__lte=6),
                                   name="weekly_period_weekday_range"),
        ]


class DateException(models.Model):
    version = models.ForeignKey(HoursVersion, on_delete=models.CASCADE,
                                related_name="exceptions")
    date = models.DateField()
    closed = models.BooleanField()
    note = models.CharField(max_length=120, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["version", "date"], name="date_exception_unique"),
        ]


class ExceptionPeriod(models.Model):
    exception = models.ForeignKey(DateException, on_delete=models.CASCADE, related_name="periods")
    opens_at = models.TimeField()
    closes_at = models.TimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(closes_at__gt=models.F("opens_at")),
                                   name="exception_period_closes_after_opens"),
        ]
