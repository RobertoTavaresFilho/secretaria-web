from types import SimpleNamespace

import pytest

from apps.identity.models import User
from apps.tenants.permissions import (
    CanManageEmployees,
    CanManageKnowledge,
    CanManageMenu,
    CanManageRestaurantSettings,
    CanViewDashboard,
    CanViewKnowledge,
    CanViewReports,
    RestaurantMember,
)


@pytest.mark.parametrize(
    ("permission", "expected"),
    [
        (CanViewDashboard, {"admin": True, "manager": True, "attendant": False}),
        (CanViewReports, {"admin": True, "manager": True, "attendant": False}),
        (CanViewKnowledge, {"admin": True, "manager": True, "attendant": False}),
        (CanManageKnowledge, {"admin": True, "manager": False, "attendant": False}),
        (CanManageMenu, {"admin": True, "manager": False, "attendant": False}),
        (CanManageEmployees, {"admin": True, "manager": False, "attendant": False}),
        (CanManageRestaurantSettings, {"admin": True, "manager": False, "attendant": False}),
    ],
)
def test_permission_matrix(permission, expected):
    check = permission()
    for role, allowed in expected.items():
        user = SimpleNamespace(is_authenticated=True, restaurant_id=1, role=role)
        assert check.has_permission(SimpleNamespace(user=user), None) is allowed


@pytest.mark.parametrize("role", [User.Role.ADMIN, User.Role.MANAGER, User.Role.ATTENDANT])
def test_all_restaurant_roles_can_access_shared_operational_resources(role):
    user = SimpleNamespace(is_authenticated=True, restaurant_id=1, role=role)

    assert RestaurantMember().has_permission(SimpleNamespace(user=user), None)
