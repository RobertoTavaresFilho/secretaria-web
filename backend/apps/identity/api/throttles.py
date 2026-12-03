import hashlib

from rest_framework.throttling import SimpleRateThrottle


class ClientRateThrottle(SimpleRateThrottle):
    """Rate limit per client address, with the rate taken from the class's own scope.

    DRF's ScopedRateThrottle reads the scope from the view's ``throttle_scope`` and
    silently allows everything when the view does not set it, so it is not used here.
    X-Forwarded-For is honoured only up to REST_FRAMEWORK["NUM_PROXIES"].
    """

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class InvitationAcceptThrottle(ClientRateThrottle):
    scope = "invitation_accept"


class InvitationCreateThrottle(ClientRateThrottle):
    scope = "invitation_create"


class PasswordResetThrottle(ClientRateThrottle):
    scope = "password_reset"


class PasswordResetConfirmThrottle(ClientRateThrottle):
    scope = "password_reset_confirm"


class LoginThrottle(ClientRateThrottle):
    scope = "login"


class LoginAccountThrottle(SimpleRateThrottle):
    """Per target account, so rotating addresses cannot guess one password indefinitely."""

    scope = "login_account"

    def get_cache_key(self, request, view):
        email = request.data.get("email") if hasattr(request.data, "get") else None
        if not isinstance(email, str) or not email.strip():
            return None
        ident = hashlib.sha256(email.strip().casefold().encode("utf-8")).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}
