"""Fail-closed production settings layered on the shared configuration."""
import os
from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
if not SECRET_KEY or SECRET_KEY == "local-development-only-secret-key":
    raise ImproperlyConfigured("SECRET_KEY must be configured for production")
if not os.environ.get("DB_PASSWORD", "").strip():
    raise ImproperlyConfigured("DB_PASSWORD must be configured for production")
if os.environ.get("DEBUG", "false").lower() == "true":
    raise ImproperlyConfigured("DEBUG must be false for production")

DEBUG = False
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("ALLOWED_HOSTS must list the production host names")

FRONTEND_URL = os.environ.get("FRONTEND_URL", "").strip().rstrip("/")
_frontend = urlparse(FRONTEND_URL)
if _frontend.scheme != "https" or _frontend.hostname in (None, "localhost", "127.0.0.1"):
    raise ImproperlyConfigured("FRONTEND_URL must be the public https URL of the web app")
CSRF_TRUSTED_ORIGINS = [f"{_frontend.scheme}://{_frontend.netloc}"]

REDIS_URL = os.environ.get("REDIS_URL", "").strip()
if not REDIS_URL:
    raise ImproperlyConfigured("REDIS_URL must be configured for production (throttle counters)")
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}
}

# Trust X-Forwarded-For / X-Forwarded-Proto only behind a known number of proxies.
NUM_PROXIES = int(os.environ.get("NUM_PROXIES", "0"))
REST_FRAMEWORK = {**REST_FRAMEWORK, "NUM_PROXIES": NUM_PROXIES}  # noqa: F405
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if NUM_PROXIES > 0 else None

WHATSAPP_APP_SECRET = os.environ.get("WHATSAPP_APP_SECRET", "").strip()
WHATSAPP_VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "").strip()
if not WHATSAPP_APP_SECRET or not WHATSAPP_VERIFY_TOKEN:
    raise ImproperlyConfigured("WHATSAPP_APP_SECRET and WHATSAPP_VERIFY_TOKEN must be configured")
WHATSAPP_TOKEN_KEYS = [
    key.strip() for key in os.environ.get("WHATSAPP_TOKEN_KEYS", "").split(",") if key.strip()
]
if not WHATSAPP_TOKEN_KEYS or DEV_WHATSAPP_TOKEN_KEY in WHATSAPP_TOKEN_KEYS:  # noqa: F405
    raise ImproperlyConfigured("WHATSAPP_TOKEN_KEYS must hold production keys, not the dev key")
if os.environ.get("WHATSAPP_FAKE_GRAPH", "false").lower() in {"true", "1"}:
    raise ImproperlyConfigured("WHATSAPP_FAKE_GRAPH must be false for production")
WHATSAPP_FAKE_GRAPH = False
if os.environ.get("ASSISTANT_FAKE", "false").lower() in {"true", "1"}:
    raise ImproperlyConfigured("ASSISTANT_FAKE must be false for production")
ASSISTANT_FAKE = False
CELERY_BROKER_URL = REDIS_URL
