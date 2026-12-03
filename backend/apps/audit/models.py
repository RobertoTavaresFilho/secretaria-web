from django.conf import settings
from django.db import models


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("Eventos de auditoria não podem ser alterados.")

    def delete(self):
        raise PermissionError("Eventos de auditoria não podem ser excluídos.")


class AuditEvent(models.Model):
    class Result(models.TextChoices):
        SUCCESS = "success", "Sucesso"
        DENIED = "denied", "Negado"
        FAILURE = "failure", "Falha"

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.PROTECT, related_name="+")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    action = models.CharField(max_length=64)
    result = models.CharField(max_length=16, choices=Result.choices, default=Result.SUCCESS)
    target_type = models.CharField(max_length=64, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [models.Index(fields=["restaurant", "-created_at"])]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionError("Eventos de auditoria não podem ser alterados.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Eventos de auditoria não podem ser excluídos.")
