from django.conf import settings
from django.db import models

from apps.tenants.querysets import TenantScopedQuerySet


class Reservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pendente de aprovação"
        CONFIRMED = "confirmed", "Confirmada"
        PRESENCE_CONFIRMED = "presence_confirmed", "Presença confirmada"
        PRESENCE_UNCONFIRMED = "presence_unconfirmed", "Presença não confirmada"
        CANCELLED = "cancelled", "Cancelada"
        DECLINED = "declined", "Recusada"
        COMPLETED = "completed", "Concluída"
        EXPIRED = "expired", "Encerrada sem comparecimento"

    class Source(models.TextChoices):
        PANEL = "panel", "Painel"
        WHATSAPP = "whatsapp", "WhatsApp"

    # States that take up a seat in the shift.
    OCCUPYING = frozenset({"confirmed", "presence_confirmed", "presence_unconfirmed",
                           "completed"})

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    customer_name = models.CharField(max_length=120)
    contact_phone = models.CharField(max_length=13)
    date = models.DateField()
    time = models.TimeField()
    party_size = models.PositiveSmallIntegerField()
    notes = models.CharField(max_length=500, blank=True)
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.PANEL)
    customer = models.ForeignKey("whatsapp.Customer", null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.CONFIRMED)
    forced = models.BooleanField(default=False)
    forced_reasons = models.JSONField(default=list)
    large_group_alert = models.BooleanField(default=False)
    large_group_seen_at = models.DateTimeField(null=True, blank=True)
    seen_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="+")
    pending_alerted_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantScopedQuerySet.as_manager()

    class Meta:
        indexes = [
            models.Index(fields=["restaurant", "date", "status"],
                         name="reservation_day_status_idx"),
            models.Index(fields=["restaurant", "status", "created_at"],
                         name="reservation_status_created_idx"),
        ]


class ReservationEvent(models.Model):
    class Kind(models.TextChoices):
        CREATED = "created", "Criada"
        UPDATED = "updated", "Alterada"
        APPROVED = "approved", "Aprovada"
        DECLINED = "declined", "Recusada"
        CANCELLED = "cancelled", "Cancelada"
        COMPLETED = "completed", "Concluída"
        EXPIRED = "expired", "Encerrada"
        FORCED = "forced", "Confirmada fora das regras"
        ALERT_SEEN = "alert_seen", "Alerta visto"

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE,
                                    related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                              on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    changes = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantScopedQuerySet.as_manager()


class ReservationDay(models.Model):
    """One row per restaurant and date; exists only so writers can lock the day."""

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    date = models.DateField()

    objects = TenantScopedQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "date"],
                                    name="reservation_day_unique"),
        ]
