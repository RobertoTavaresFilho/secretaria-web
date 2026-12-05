from django.core.management.base import BaseCommand, CommandError

from apps.whatsapp.models import WhatsAppConnection
from apps.whatsapp.services.connection import disconnect


class Command(BaseCommand):
    help = "Desconecta o WhatsApp de um restaurante, mantendo vínculo e histórico."

    def add_arguments(self, parser):
        parser.add_argument("--restaurant", required=True, help="Slug do restaurante.")

    def handle(self, *args, restaurant, **options):
        connection = WhatsAppConnection.objects.filter(restaurant__slug=restaurant).first()
        if connection is None:
            raise CommandError(f"Restaurante '{restaurant}' não tem conexão de WhatsApp.")
        disconnect(connection, None)
        self.stdout.write(self.style.SUCCESS("WhatsApp desconectado."))
