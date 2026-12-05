from django.urls import path

from apps.whatsapp.api import panel
from apps.whatsapp.api.webhook import webhook_view

urlpatterns = [
    path("webhook/", webhook_view, name="whatsapp-webhook"),
    path("", panel.overview_view, name="whatsapp-overview"),
    path("settings/", panel.settings_view, name="whatsapp-settings"),
    path("disconnect/", panel.disconnect_view, name="whatsapp-disconnect"),
    path("messages/", panel.messages_view, name="whatsapp-messages"),
]
