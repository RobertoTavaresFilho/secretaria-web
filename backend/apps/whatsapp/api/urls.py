from django.urls import path

from apps.whatsapp.api import conversations, panel
from apps.whatsapp.api.webhook import webhook_view

urlpatterns = [
    path("webhook/", webhook_view, name="whatsapp-webhook"),
    path("", panel.overview_view, name="whatsapp-overview"),
    path("settings/", panel.settings_view, name="whatsapp-settings"),
    path("disconnect/", panel.disconnect_view, name="whatsapp-disconnect"),
    path("messages/", panel.messages_view, name="whatsapp-messages"),
    path("conversations/", conversations.list_view, name="whatsapp-conversations"),
    path("conversations/<int:pk>/", conversations.detail_view, name="whatsapp-conversation"),
    path("conversations/<int:pk>/messages/", conversations.messages_view,
         name="whatsapp-conversation-messages"),
    path("conversations/<int:pk>/assume/", conversations.assume_view,
         name="whatsapp-conversation-assume"),
    path("conversations/<int:pk>/transfer/", conversations.transfer_view,
         name="whatsapp-conversation-transfer"),
    path("conversations/<int:pk>/close/", conversations.close_view,
         name="whatsapp-conversation-close"),
    path("conversations/<int:pk>/return/", conversations.return_view,
         name="whatsapp-conversation-return"),
    path("conversations/<int:pk>/reply/", conversations.reply_view,
         name="whatsapp-conversation-reply"),
]
