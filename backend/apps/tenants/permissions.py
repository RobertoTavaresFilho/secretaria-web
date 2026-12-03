from rest_framework.permissions import BasePermission


class RolePermission(BasePermission):
    allowed_roles = frozenset()

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.restaurant_id is not None
            and user.role in self.allowed_roles
        )


class RestaurantMember(RolePermission):
    allowed_roles = frozenset({"admin", "manager", "attendant"})


class CanViewDashboard(RolePermission):
    allowed_roles = frozenset({"admin", "manager"})


class CanViewReports(CanViewDashboard):
    pass


class CanViewKnowledge(CanViewDashboard):
    pass


class CanManageKnowledge(RolePermission):
    allowed_roles = frozenset({"admin"})


class CanManageMenu(CanManageKnowledge):
    pass


class CanManageEmployees(CanManageKnowledge):
    pass


class CanManageRestaurantSettings(CanManageKnowledge):
    pass
