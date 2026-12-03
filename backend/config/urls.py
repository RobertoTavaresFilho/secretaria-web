"""URL routes for the initial API shell."""
from django.http import JsonResponse
from django.urls import include, path


def health(request):
    """Return a minimal liveness response."""
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/auth/", include("apps.identity.api.urls")),
    path("api/employees/", include("apps.identity.api.employee_urls")),
]
