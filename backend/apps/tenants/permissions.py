from django.contrib.auth import get_user_model
from rest_framework.permissions import BasePermission


class RolePermission(BasePermission):
    allowed_roles = frozenset()

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.restaurant_id is not None):
            return False
        allowed = user.role in self.allowed_roles
        if not allowed and isinstance(user, get_user_model()):
            from apps.audit.models import AuditEvent
            from apps.audit.services import record_event

            record_event(
                actor=user, tenant=user.restaurant, action="authorization.denied",
                result=AuditEvent.Result.DENIED,
                metadata={"permission": type(self).__name__,
                          "method": getattr(request, "method", "")},
            )
        return allowed


class RestaurantMember(RolePermission):
    allowed_roles = frozenset({"admin", "manager", "attendant"})


class CanViewDashboard(RolePermission):
    allowed_roles = frozenset({"admin", "manager"})


class CanViewReports(CanViewDashboard):
    pass


class CanViewKnowledge(CanViewDashboard):
    pass


class CanViewConfiguration(CanViewDashboard):
    pass


class CanManageKnowledge(RolePermission):
    allowed_roles = frozenset({"admin"})


class CanManageMenu(CanManageKnowledge):
    pass


class CanManageEmployees(CanManageKnowledge):
    pass


class CanManageRestaurantSettings(CanManageKnowledge):
    pass
