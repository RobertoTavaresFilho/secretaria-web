from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.audit.services import record_event
from apps.identity.api.serializers import (
    InvitationAcceptSerializer,
    InvitationCreateSerializer,
    LoginSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
)
from apps.identity.api.throttles import (
    InvitationAcceptThrottle,
    InvitationCreateThrottle,
    LoginAccountThrottle,
    LoginThrottle,
    PasswordResetConfirmThrottle,
    PasswordResetThrottle,
)
from apps.identity.services.invitations import (
    WeakPasswordError,
    accept_invitation,
    create_invitation,
)
from apps.identity.services.password_reset import confirm_password_reset, request_password_reset
from apps.identity.services.sessions import revoke_user_sessions
from apps.tenants.permissions import CanManageEmployees


@ensure_csrf_cookie
@api_view(["GET"])
@permission_classes([AllowAny])
def csrf_view(request):
    return Response({"csrfToken": get_token(request)})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle, LoginAccountThrottle])
def login_view(request):
    SessionAuthentication().enforce_csrf(request._request)
    serializer = LoginSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {"detail": "E-mail ou senha inválidos."}, status=status.HTTP_400_BAD_REQUEST
        )
    email = serializer.validated_data["email"].strip().casefold()
    user = authenticate(request, email=email, password=serializer.validated_data["password"])
    if user is None or not user.is_active:
        return Response(
            {"detail": "E-mail ou senha inválidos."}, status=status.HTTP_400_BAD_REQUEST
        )
    revoked = revoke_user_sessions(user)
    login(request, user)
    record_event(actor=user, tenant=user.restaurant, action="session.login",
                 target_type="user", target_id=user.pk, metadata={"sessions_revoked": revoked})
    return Response({"id": user.pk, "email": user.email, "name": user.full_name,
                     "tenantId": user.restaurant_id, "role": user.role})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me_view(request):
    user = request.user
    return Response({"id": user.pk, "email": user.email, "name": user.full_name,
                     "tenantId": user.restaurant_id, "role": user.role})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout_view(request):
    user = request.user
    record_event(actor=user, tenant=user.restaurant, action="session.logout",
                 target_type="user", target_id=user.pk)
    logout(request)
    return Response({"status": "logged_out"})


@api_view(["POST"])
@permission_classes([CanManageEmployees])
@throttle_classes([InvitationCreateThrottle])
def create_invitation_view(request):
    serializer = InvitationCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        invitation, _token = create_invitation(
            tenant=request.user.restaurant,
            invited_by=request.user,
            **serializer.validated_data,
        )
    except ValueError:
        return Response(
            {"detail": "Não foi possível criar o convite."}, status=status.HTTP_400_BAD_REQUEST
        )
    record_event(actor=request.user, tenant=request.user.restaurant, action="invitation.created",
                 target_type="invitation", target_id=invitation.pk,
                 metadata={"role": invitation.role})
    return Response({"status": "sent"}, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([InvitationAcceptThrottle])
def accept_invitation_view(request):
    serializer = InvitationAcceptSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        accept_invitation(**serializer.validated_data)
    except WeakPasswordError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    except ValueError:
        return Response(
            {"detail": "Convite inválido ou expirado."}, status=status.HTTP_400_BAD_REQUEST
        )
    return Response({"status": "accepted"}, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset_view(request):
    serializer = PasswordResetRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    request_password_reset(serializer.validated_data["email"])
    return Response(
        {"detail": "Se a conta existir, enviaremos as instruções por e-mail."},
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetConfirmThrottle])
def password_reset_confirm_view(request):
    serializer = PasswordResetConfirmSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        confirm_password_reset(**serializer.validated_data)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response({"status": "password_updated"}, status=status.HTTP_200_OK)


