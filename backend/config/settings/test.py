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

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = False

# The environment (Compose enables the fake assistant) must not leak into tests.
ASSISTANT_FAKE = False
ANTHROPIC_API_KEY = ""
