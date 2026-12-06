from django.conf import settings

from apps.whatsapp.models import WhatsAppConnection


def assistant_available() -> bool:
    return bool(settings.ANTHROPIC_API_KEY) or bool(settings.ASSISTANT_FAKE)


def assistant_active(restaurant) -> bool:
    if not assistant_available():
        return False
    return WhatsAppConnection.objects.filter(
        restaurant=restaurant, assistant_enabled=True,
        status__in=(WhatsAppConnection.Status.ACTIVE,
                    WhatsAppConnection.Status.CONNECTING)).exists()
