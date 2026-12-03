from django.conf import settings


def frontend_link(path):
    """Absolute URL to a page of the web app, for links sent by e-mail."""
    base = getattr(settings, "FRONTEND_URL", "http://localhost:5173").rstrip("/")
    return f"{base}/{path.lstrip('/')}"
