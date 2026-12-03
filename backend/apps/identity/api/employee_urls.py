from django.urls import path

from apps.identity.api import employees

urlpatterns = [
    path("", employees.employee_list_view, name="employee-list"),
    path("<int:pk>/", employees.employee_detail_view, name="employee-detail"),
    path(
        "<int:pk>/revoke-sessions/",
        employees.employee_revoke_sessions_view,
        name="employee-revoke-sessions",
    ),
]
