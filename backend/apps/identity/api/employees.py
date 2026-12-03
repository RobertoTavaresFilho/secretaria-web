from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.audit.services import record_event
from apps.identity.models import User
from apps.identity.services.sessions import revoke_user_sessions
from apps.tenants.permissions import CanManageEmployees
from apps.tenants.querysets import TenantScopedQuerySet

ASSIGNABLE_ROLES = (User.Role.MANAGER, User.Role.ATTENDANT)


class EmployeeSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="full_name", read_only=True)

    class Meta:
        model = User
        fields = ("id", "email", "name", "role", "is_active", "date_joined")
        read_only_fields = fields


class EmployeeUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=ASSIGNABLE_ROLES, required=False)
    is_active = serializers.BooleanField(required=False)
    full_name = serializers.CharField(max_length=180, required=False, allow_blank=True)


def employees_for(user):
    """Employees visible to the authenticated user; tenant comes only from the session."""
    return TenantScopedQuerySet(User, using="default").for_user(user)


@api_view(["GET"])
@permission_classes([CanManageEmployees])
def employee_list_view(request):
    return Response(EmployeeSerializer(employees_for(request.user), many=True).data)


@api_view(["GET", "PATCH"])
@permission_classes([CanManageEmployees])
def employee_detail_view(request, pk):
    employee = get_object_or_404(employees_for(request.user), pk=pk)
    if request.method == "GET":
        return Response(EmployeeSerializer(employee).data)

    serializer = EmployeeUpdateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    changes = serializer.validated_data
    if employee.pk == request.user.pk and (
        changes.get("is_active") is False or changes.get("role", employee.role) != employee.role
    ):
        return Response(
            {"detail": "Você não pode desativar nem alterar o próprio perfil."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if employee.role == User.Role.ADMIN and "role" in changes:
        return Response(
            {"detail": "O perfil de administrador não pode ser alterado por esta operação."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    metadata = {"fields": sorted(changes)}
    if "role" in changes:
        metadata.update(role=changes["role"], previous_role=employee.role)
    if "is_active" in changes:
        metadata.update(is_active=changes["is_active"], previous_is_active=employee.is_active)
    for field, value in changes.items():
        setattr(employee, field, value)
    employee.save(update_fields=list(changes) or None)
    if changes.get("is_active") is False:
        metadata["sessions_revoked"] = revoke_user_sessions(employee)
    record_event(actor=request.user, tenant=request.user.restaurant, action="employee.updated",
                 target_type="user", target_id=employee.pk, metadata=metadata)
    return Response(EmployeeSerializer(employee).data)


@api_view(["POST"])
@permission_classes([CanManageEmployees])
def employee_revoke_sessions_view(request, pk):
    employee = get_object_or_404(employees_for(request.user), pk=pk)
    revoked = revoke_user_sessions(employee)
    record_event(actor=request.user, tenant=request.user.restaurant, action="session.revoked",
                 target_type="user", target_id=employee.pk, metadata={"sessions_revoked": revoked})
    return Response({"status": "sessions_revoked"})
