from django.db import models

from apps.tenants.querysets import TenantScopedQuerySet
from apps.whatsapp.crypto import decrypt_token, encrypt_token


class WhatsAppConnection(models.Model):
    class Status(models.TextChoices):
        CONNECTING = "connecting", "Conectando"
        ACTIVE = "active", "Ativa"
        FAILED = "failed", "Com falha"
        DISCONNECTED = "disconnected", "Desconectada"

    restaurant = models.OneToOneField("tenants.Restaurant", on_delete=models.CASCADE,
                                      related_name="whatsapp_connection")
    phone_number_id = models.CharField(max_length=64, unique=True)
    waba_id = models.CharField(max_length=64)
    display_phone = models.CharField(max_length=32)
    token_encrypted = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.CONNECTING)
    failure_reason = models.CharField(max_length=200, blank=True)
    assistant_name = models.CharField(max_length=60, blank=True)
    welcome_message = models.TextField(max_length=1000, blank=True)
    assistant_enabled = models.BooleanField(default=False)
    activated_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantScopedQuerySet.as_manager()

    def set_token(self, token: str) -> None:
        self.token_encrypted = encrypt_token(token)

    def get_token(self) -> str:
        return decrypt_token(self.token_encrypted)


class Customer(models.Model):
    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    wa_id = models.CharField(max_length=32)
    profile_name = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantScopedQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "wa_id"],
                                    name="whatsapp_unique_customer_per_restaurant"),
        ]


class Conversation(models.Model):
    class Status(models.TextChoices):
        AUTOMATION = "automation", "Automação ativa"
        WAITING_HUMAN = "waiting_human", "Aguardando atendimento"
        HUMAN = "human", "Em atendimento"
        CLOSED = "closed", "Concluída"

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="conversations")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.AUTOMATION)
    created_at = models.DateTimeField(auto_now_add=True)
    last_inbound_at = models.DateTimeField(null=True, blank=True)
    assigned_to = models.ForeignKey("identity.User", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    handoff_reason = models.CharField(max_length=120, blank=True)
    waiting_since = models.DateTimeField(null=True, blank=True)
    assigned_at = models.DateTimeField(null=True, blank=True)
    last_human_activity_at = models.DateTimeField(null=True, blank=True)
    alert_level = models.PositiveSmallIntegerField(default=0)

    objects = TenantScopedQuerySet.as_manager()


class ConversationEvent(models.Model):
    class Kind(models.TextChoices):
        HANDOFF = "handoff", "Encaminhada"
        ASSIGNED = "assigned", "Assumida"
        TRANSFERRED = "transferred", "Transferida"
        CLOSED = "closed", "Concluída"
        RETURNED = "returned", "Devolvida"
        AUTO_RETURNED = "auto_returned", "Devolvida automaticamente"
        ALERT = "alert", "Alerta"
        REOPENED = "reopened", "Reaberta"

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE,
                                     related_name="events")
    actor = models.ForeignKey("identity.User", null=True, blank=True,
                              on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    from_status = models.CharField(max_length=16, blank=True)
    to_status = models.CharField(max_length=16, blank=True)
    reason = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantScopedQuerySet.as_manager()


class Message(models.Model):
    class Direction(models.TextChoices):
        INBOUND = "inbound", "Recebida"
        OUTBOUND = "outbound", "Enviada"

    class Kind(models.TextChoices):
        TEXT = "text", "Texto"
        AUDIO = "audio", "Áudio"
        IMAGE = "image", "Imagem"
        DOCUMENT = "document", "Documento"
        LOCATION = "location", "Localização"
        STICKER = "sticker", "Figurinha"
        OTHER = "other", "Outro"

    class Status(models.TextChoices):
        RECEIVED = "received", "Recebida"
        PENDING = "pending", "Pendente"
        SENT = "sent", "Enviada"
        DELIVERED = "delivered", "Entregue"
        READ = "read", "Lida"
        FAILED = "failed", "Falhou"
        NOT_SENT_WINDOW = "not_sent_window", "Não enviada (fora da janela de 24h)"
        CANCELLED = "cancelled", "Cancelada: atendimento humano"

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE,
                                     related_name="messages")
    direction = models.CharField(max_length=8, choices=Direction.choices)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.TEXT)
    text = models.TextField(blank=True)
    transcript = models.TextField(blank=True)
    media_id = models.CharField(max_length=128, blank=True)
    provider_message_id = models.CharField(max_length=128, null=True, blank=True, unique=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RECEIVED)
    failure_reason = models.CharField(max_length=200, blank=True)
    is_welcome = models.BooleanField(default=False)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey("identity.User", null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="+")

    objects = TenantScopedQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conversation"],
                                    condition=models.Q(is_welcome=True),
                                    name="whatsapp_single_welcome_per_conversation"),
        ]


class WebhookEvent(models.Model):
    class Status(models.TextChoices):
        RECEIVED = "received", "Recebido"
        PROCESSED = "processed", "Processado"
        FAILED = "failed", "Falhou"
        IGNORED = "ignored", "Ignorado"

    event_key = models.CharField(max_length=255, unique=True)
    restaurant = models.ForeignKey("tenants.Restaurant", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    phone_number_id = models.CharField(max_length=64, blank=True)
    payload = models.JSONField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RECEIVED)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    objects = TenantScopedQuerySet.as_manager()
