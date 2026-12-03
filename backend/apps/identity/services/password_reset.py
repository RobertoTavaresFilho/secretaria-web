from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.audit.services import record_event
from apps.identity.models import User
from apps.identity.services.links import frontend_link


def request_password_reset(email):
    normalized_email = email.strip().casefold()
    user = User.objects.filter(email=normalized_email, is_active=True).first()
    if user is None:
        return
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    send_mail(
        subject="Redefinição de senha da Secretaria Web",
        message=(
            "Para redefinir sua senha, acesse:\n"
            f"{frontend_link(f'redefinir-senha/confirmar/{uid}/{token}')}\n"
            "Se você não pediu a redefinição, ignore este e-mail."
        ),
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        recipient_list=[user.email],
        fail_silently=False,
    )


def confirm_password_reset(*, uid, token, password):
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError
    from django.utils.encoding import force_str
    from django.utils.http import urlsafe_base64_decode

    try:
        user_id = force_str(urlsafe_base64_decode(uid))
        user = User.objects.get(pk=user_id, is_active=True)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist) as exc:
        raise ValueError("Link inválido ou expirado.") from exc
    if not default_token_generator.check_token(user, token):
        raise ValueError("Link inválido ou expirado.")
    try:
        validate_password(password, user)
    except ValidationError as exc:
        raise ValueError("A senha não atende aos critérios mínimos.") from exc
    from django.db import transaction

    with transaction.atomic():
        user.set_password(password)
        user.save(update_fields=["password"])
        record_event(actor=user, tenant=user.restaurant, action="password.reset_completed",
                     target_type="user", target_id=user.pk)
