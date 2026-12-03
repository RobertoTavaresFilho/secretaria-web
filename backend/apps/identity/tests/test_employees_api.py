import pytest
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.tenants.models import Restaurant

PASSWORD = "Initial-password-123"


@pytest.fixture
def tenants(db):
    return (
        Restaurant.objects.create(name="Primeiro", slug="primeiro"),
        Restaurant.objects.create(name="Segundo", slug="segundo"),
    )


def make_user(email, tenant, role):
    return User.objects.create_user(
        email=email, password=PASSWORD, restaurant=tenant, role=role, is_active=True
    )


@pytest.fixture
def people(tenants):
    first, second = tenants
    return {
        "admin": make_user("admin@example.com", first, User.Role.ADMIN),
        "manager": make_user("manager@example.com", first, User.Role.MANAGER),
        "attendant": make_user("attendant@example.com", first, User.Role.ATTENDANT),
        "foreign": make_user("foreign@example.com", second, User.Role.ATTENDANT),
    }


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.mark.django_db
def test_admin_lists_only_employees_of_own_tenant(people):
    response = client_for(people["admin"]).get("/api/employees/?tenant_id=999")

    assert response.status_code == 200
    emails = {item["email"] for item in response.json()}
    assert emails == {"admin@example.com", "manager@example.com", "attendant@example.com"}


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["manager", "attendant"])
def test_non_admin_cannot_list_or_change_employees(people, role):
    client = client_for(people[role])
    target = people["attendant"]

    assert client.get("/api/employees/").status_code == 403
    response = client.patch(f"/api/employees/{target.pk}/", {"is_active": False}, format="json")
    assert response.status_code == 403
    target.refresh_from_db()
    assert target.is_active is True


@pytest.mark.django_db
def test_anonymous_cannot_access_employees(people):
    assert APIClient().get("/api/employees/").status_code in (401, 403)


@pytest.mark.django_db
def test_admin_gets_404_for_other_tenant_employee_and_cannot_change_it(people):
    client = client_for(people["admin"])
    foreign = people["foreign"]

    assert client.get(f"/api/employees/{foreign.pk}/").status_code == 404
    response = client.patch(
        f"/api/employees/{foreign.pk}/", {"is_active": False, "role": "manager"}, format="json"
    )
    assert response.status_code == 404
    assert client.post(f"/api/employees/{foreign.pk}/revoke-sessions/").status_code == 404
    foreign.refresh_from_db()
    assert foreign.is_active is True
    assert foreign.role == User.Role.ATTENDANT


@pytest.mark.django_db
def test_admin_updates_employee_role_and_status_in_own_tenant(people):
    target = people["attendant"]

    response = client_for(people["admin"]).patch(
        f"/api/employees/{target.pk}/",
        {"role": "manager", "is_active": False, "restaurant": 999, "email": "x@example.com"},
        format="json",
    )

    assert response.status_code == 200
    target.refresh_from_db()
    assert target.role == User.Role.MANAGER
    assert target.is_active is False
    assert target.email == "attendant@example.com"
    assert target.restaurant == people["admin"].restaurant


@pytest.mark.django_db
def test_admin_cannot_promote_employee_to_admin(people):
    target = people["attendant"]

    response = client_for(people["admin"]).patch(
        f"/api/employees/{target.pk}/", {"role": "admin"}, format="json"
    )

    assert response.status_code == 400
    target.refresh_from_db()
    assert target.role == User.Role.ATTENDANT


@pytest.mark.django_db
def test_admin_cannot_deactivate_or_demote_self(people):
    admin = people["admin"]
    client = client_for(admin)

    url = f"/api/employees/{admin.pk}/"
    assert client.patch(url, {"is_active": False}, format="json").status_code == 400
    assert client.patch(url, {"role": "manager"}, format="json").status_code == 400
    admin.refresh_from_db()
    assert admin.is_active is True
    assert admin.role == User.Role.ADMIN


def login(client, email):
    token = client.get("/api/auth/csrf/").cookies["csrftoken"].value
    return client.post(
        "/api/auth/login/", {"email": email, "password": PASSWORD},
        format="json", HTTP_X_CSRFTOKEN=token,
    )


@pytest.mark.django_db
def test_admin_revokes_employee_sessions_and_deactivation_ends_them(people):
    employee_client = APIClient(enforce_csrf_checks=True)
    assert login(employee_client, "attendant@example.com").status_code == 200
    assert employee_client.get("/api/auth/me/").status_code == 200
    target = people["attendant"]

    response = client_for(people["admin"]).post(f"/api/employees/{target.pk}/revoke-sessions/")

    assert response.status_code == 200
    assert employee_client.get("/api/auth/me/").status_code != 200

    assert login(employee_client, "attendant@example.com").status_code == 200
    client_for(people["admin"]).patch(
        f"/api/employees/{target.pk}/", {"is_active": False}, format="json"
    )
    assert employee_client.get("/api/auth/me/").status_code != 200
