"""Local development settings. Never select this module in production."""
import os

from .base import *  # noqa: F403

DEBUG = os.environ.get("DEBUG", "true").lower() == "true"
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
