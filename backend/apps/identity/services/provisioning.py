from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.audit.services import record_event
from apps.identity.models import User, UserManager
from apps.identity.services.password_reset import request_password_reset
from apps.tenants.models import Restaurant
from apps.tenants.validators import validate_timezone


def provision_tenant(*, name, slug, admin_email, timezone="America/Sao_Paulo"):
    """Internal-only: create a restaurant and its first administrator.

    The admin gets no usable password; a password-definition link is e-mailed
    through the regular reset flow, so no secret is ever printed or stored.
    """
    try:
        validate_timezone(timezone)
    except ValidationError as exc:
        raise ValueError("Fuso horário inválido.") from exc
    email = UserManager.normalize_address(admin_email)
    if Restaurant.objects.filter(slug=slug).exists():
        raise ValueError(f"Já existe um restaurante com o slug '{slug}'.")
    if User.objects.filter(email=email).exists():
        raise ValueError("Já existe uma conta com este e-mail.")
    try:
        with transaction.atomic():
            restaurant = Restaurant.objects.create(name=name, slug=slug, timezone=timezone)
            admin = User.objects.create_user(
                email=email, restaurant=restaurant, role=User.Role.ADMIN, is_active=True
            )
            record_event(actor=None, tenant=restaurant, action="tenant.provisioned",
                         target_type="user", target_id=admin.pk, metadata={"role": admin.role})
    except IntegrityError as exc:
        raise ValueError("Restaurante ou e-mail já cadastrado.") from exc
    request_password_reset(admin.email)
    return admin
