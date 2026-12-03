"""Fast test settings; CI may override the database for PostgreSQL runs."""
from .base import *  # noqa: F403

DEBUG = False
if not __import__("os").environ.get("DB_HOST"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }
