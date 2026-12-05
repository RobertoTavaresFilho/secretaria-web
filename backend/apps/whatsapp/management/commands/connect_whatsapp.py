import os
import sys

from django.core.management.base import BaseCommand, CommandError

from apps.tenants.models import Restaurant
from apps.whatsapp.graph import GraphError
from apps.whatsapp.services.connection import connect


class Command(BaseCommand):
    help = "Conecta (ou reconecta) o número de WhatsApp de um restaurante (uso interno)."

    def add_arguments(self, parser):
        parser.add_argument("--restaurant", required=True, help="Slug do restaurante.")
        parser.add_argument("--phone-number-id", required=True)
        parser.add_argument("--waba-id", required=True)
        parser.add_argument("--display-phone", required=True)
        parser.add_argument("--token-stdin", action="store_true",
                            help="Lê o token da entrada padrão em vez de WHATSAPP_ACCESS_TOKEN.")

    def handle(self, *args, restaurant, phone_number_id, waba_id, display_phone,
               token_stdin=False, **options):
        token = (sys.stdin.readline() if token_stdin
                 else os.environ.get("WHATSAPP_ACCESS_TOKEN", "")).strip()
        if not token:
            raise CommandError("Token ausente: defina WHATSAPP_ACCESS_TOKEN ou use --token-stdin.")
        try:
            tenant = Restaurant.objects.get(slug=restaurant)
        except Restaurant.DoesNotExist:
            raise CommandError(f"Restaurante '{restaurant}' não encontrado.") from None
        try:
            connect(restaurant=tenant, phone_number_id=phone_number_id, waba_id=waba_id,
                    display_phone=display_phone, token=token)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        except GraphError as exc:
            raise CommandError(f"Token ou número inválido na Meta: {exc.detail}") from exc
        self.stdout.write(self.style.SUCCESS(
            "Conexão salva como Conectando. Envie uma mensagem de qualquer celular para "
            f"{display_phone} para ativar."
        ))
