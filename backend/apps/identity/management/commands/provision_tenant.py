from django.core.management.base import BaseCommand, CommandError

from apps.identity.services.provisioning import provision_tenant


class Command(BaseCommand):
    help = "Cria um restaurante e seu primeiro administrador (uso interno; sem cadastro público)."

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True, help="Nome do restaurante.")
        parser.add_argument("--slug", required=True, help="Identificador único do restaurante.")
        parser.add_argument(
            "--admin-email", required=True, help="E-mail do primeiro administrador."
        )
        parser.add_argument(
            "--timezone", default="America/Sao_Paulo", help="Fuso horário (IANA) do restaurante."
        )

    def handle(self, *args, name, slug, admin_email, timezone, **options):
        try:
            admin = provision_tenant(name=name, slug=slug, admin_email=admin_email,
                                    timezone=timezone)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(
            f"Restaurante '{admin.restaurant.name}' criado. "
            f"Link para definir a senha enviado para {admin.email}."
        ))
