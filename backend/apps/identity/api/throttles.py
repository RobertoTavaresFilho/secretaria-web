from rest_framework.throttling import ScopedRateThrottle


class InvitationAcceptThrottle(ScopedRateThrottle):
    scope = "invitation_accept"


class InvitationCreateThrottle(ScopedRateThrottle):
    scope = "invitation_create"


class PasswordResetThrottle(ScopedRateThrottle):
    scope = "password_reset"


class PasswordResetConfirmThrottle(ScopedRateThrottle):
    scope = "password_reset_confirm"
