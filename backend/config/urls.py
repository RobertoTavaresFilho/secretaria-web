"""URL routes for the initial API shell."""
from django.http import JsonResponse
from django.urls import include, path

from apps.audit.api import audit_event_list_view
from apps.tenants.api.profile import restaurant_profile_view


def health(request):
    """Return a minimal liveness response."""
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/auth/", include("apps.identity.api.urls")),
    path("api/audit-events/", audit_event_list_view, name="audit-event-list"),
    path("api/restaurant/", restaurant_profile_view, name="restaurant-profile"),
    path("api/employees/", include("apps.identity.api.employee_urls")),
    path("api/config/", include("apps.configuration.api.urls")),
    path("api/whatsapp/", include("apps.whatsapp.api.urls")),
    path("api/reservations/", include("apps.reservations.api.urls")),
]
