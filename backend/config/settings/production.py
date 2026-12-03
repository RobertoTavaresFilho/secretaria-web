"""Fail-closed production settings layered on the shared configuration."""
import os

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
