from django.db import models

from apps.tenants.querysets import TenantScopedQuerySet


class AssistantRun(models.Model):
    """Registro de cada tentativa de resposta automática (sem conteúdo de mensagens)."""

    class Outcome(models.TextChoices):
        ANSWERED = "answered", "Respondida"
        HANDED_OFF = "handed_off", "Encaminhada"
        FAILED = "failed", "Falhou"
        SKIPPED = "skipped", "Ignorada"

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    conversation = models.ForeignKey("whatsapp.Conversation", on_delete=models.CASCADE,
                                     related_name="+")
    trigger_message = models.ForeignKey("whatsapp.Message", null=True, blank=True,
                                        on_delete=models.SET_NULL, related_name="+")
    outcome = models.CharField(max_length=16, choices=Outcome.choices)
    handoff_reason = models.CharField(max_length=60, blank=True)
    tool_calls = models.JSONField(default=list)
    model = models.CharField(max_length=64, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cache_read_tokens = models.PositiveIntegerField(default=0)
    cache_write_tokens = models.PositiveIntegerField(default=0)
    duration_ms = models.PositiveIntegerField(default=0)
    request_id = models.CharField(max_length=64, blank=True)
    error_code = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantScopedQuerySet.as_manager()

    class Meta:
        indexes = [models.Index(fields=["conversation", "outcome", "created_at"],
                                name="assistantrun_rate_idx")]
