from django.urls import path

from apps.whatsapp.api.webhook import webhook_view

urlpatterns = [
    path("webhook/", webhook_view, name="whatsapp-webhook"),
]
