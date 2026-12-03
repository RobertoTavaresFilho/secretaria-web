import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.identity.models import Invitation, User, UserManager
from apps.identity.services.links import frontend_link


class WeakPasswordError(ValueError):
    """The chosen password does not meet the password policy."""


def create_invitation(*, tenant, email, role, invited_by=None):
    if role not in (User.Role.MANAGER, User.Role.ATTENDANT):
        raise ValueError("Perfil de convite inválido.")
    normalized_email = UserManager.normalize_address(email)
    if User.objects.filter(email=normalized_email).exists():
        raise ValueError("Não foi possível criar o convite.")

    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = timezone.now() + timedelta(
        hours=getattr(settings, "INVITATION_TOKEN_TTL_HOURS", 24)
    )
    with transaction.atomic():
        Invitation.objects.filter(
            email=normalized_email,
            restaurant=tenant,
            consumed_at__isnull=True,
            revoked_at__isnull=True,
        ).update(revoked_at=timezone.now())
        invitation = Invitation.objects.create(
            email=normalized_email,
            restaurant=tenant,
            role=role,
            token_digest=digest,
            invited_by=invited_by,
            expires_at=expires_at,
        )
    send_mail(
        subject="Convite para acessar a Secretaria Web",
        message=(
            "Você foi convidado para acessar a Secretaria Web.\n"
            f"Crie sua senha em: {frontend_link('aceitar-convite')}?token={token}\n"
            "O link vale por tempo limitado e só pode ser usado uma vez."
        ),
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        recipient_list=[normalized_email],
        fail_silently=False,
    )
    return invitation, token


def accept_invitation(*, token, password):
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with transaction.atomic():
        try:
            invitation = Invitation.objects.select_for_update().get(token_digest=digest)
        except Invitation.DoesNotExist as exc:
            raise ValueError("Convite inválido ou expirado.") from exc
        if not invitation.is_usable():
            raise ValueError("Convite inválido ou expirado.")
        try:
            validate_password(password, User(email=invitation.email))
        except ValidationError as exc:
            raise WeakPasswordError("A senha não atende aos critérios mínimos.") from exc
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    email=invitation.email,
                    password=password,
                    restaurant=invitation.restaurant,
                    role=invitation.role,
                    is_active=True,
                )
        except IntegrityError as exc:
            # The e-mail already has an account (e.g. it accepted another tenant's invite).
            raise ValueError("Convite inválido ou expirado.") from exc
        invitation.consumed_at = timezone.now()
        invitation.save(update_fields=["consumed_at"])
        record_event(actor=user, tenant=invitation.restaurant, action="invitation.accepted",
                     target_type="invitation", target_id=invitation.pk,
                     metadata={"role": invitation.role})
        return user
