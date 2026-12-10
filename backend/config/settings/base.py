"""Shared base settings for the modular Django monolith."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
SECRET_KEY = os.environ.get("SECRET_KEY", "local-development-only-secret-key")
DEBUG = os.environ.get("DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.tenants.apps.TenantsConfig",
    "apps.identity.apps.IdentityConfig",
    "apps.audit.apps.AuditConfig",
    "apps.configuration.apps.ConfigurationConfig",
    "apps.whatsapp.apps.WhatsAppConfig",
    "apps.reservations.apps.ReservationsConfig",
    "apps.assistant.apps.AssistantConfig",
]
AUTH_USER_MODEL = "identity.User"
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "invitation_create": os.environ.get("INVITATION_CREATE_RATE", "30/hour"),
        "invitation_accept": os.environ.get("INVITATION_ACCEPT_RATE", "10/hour"),
        "password_reset": os.environ.get("PASSWORD_RESET_RATE", "5/hour"),
        "password_reset_confirm": os.environ.get("PASSWORD_RESET_CONFIRM_RATE", "10/hour"),
        "login": os.environ.get("LOGIN_RATE", "10/minute"),
        "login_account": os.environ.get("LOGIN_ACCOUNT_RATE", "20/hour"),
        "whatsapp_webhook": os.environ.get("WHATSAPP_WEBHOOK_RATE", "600/minute"),
    },
    # Number of trusted reverse proxies in front of the app. 0 = ignore X-Forwarded-For,
    # so clients cannot pick their own throttle identity.
    "NUM_PROXIES": int(os.environ.get("NUM_PROXIES", "0")),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "apps.identity.validators.MinimumDistinctCharactersValidator"},
]

if os.environ.get("REDIS_URL"):
    # Shared cache so throttle counters hold across worker processes.
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": os.environ["REDIS_URL"],
        }
    }

EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "false").lower() == "true"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "no-reply@secretaria.local")
# Public URL of the web app, used to build links in e-mails.
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")
PASSWORD_RESET_TIMEOUT = int(os.environ.get("PASSWORD_RESET_TIMEOUT", "3600"))

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = []
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

if os.environ.get("DB_HOST"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("DB_NAME", "secretaria"),
            "USER": os.environ.get("DB_USER", "secretaria"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ["DB_HOST"],
            "PORT": os.environ.get("DB_PORT", "5432"),
            "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Fortaleza"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SAMESITE = "Lax"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"redact_sensitive": {"()": "config.logging.RedactSensitiveDataFilter"}},
    "formatters": {"json": {"()": "config.logging.JsonFormatter"}},
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["redact_sensitive"],
            "formatter": "json",
        }
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}

# WhatsApp Cloud API. The development defaults below are public on purpose and are
# refused by production.py; never use them with a real number.
DEV_WHATSAPP_TOKEN_KEY = "J_ICnz1g7c0M7MCRqDv1q-_Oc721JjDeFNyFMx1SRv4="
WHATSAPP_APP_SECRET = os.environ.get("WHATSAPP_APP_SECRET", "dev-app-secret")
WHATSAPP_VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "dev-verify-token")
# Comma-separated Fernet keys: the first encrypts, all of them decrypt (rotation).
WHATSAPP_TOKEN_KEYS = [
    key.strip()
    for key in os.environ.get("WHATSAPP_TOKEN_KEYS", DEV_WHATSAPP_TOKEN_KEY).split(",")
    if key.strip()
]
WHATSAPP_GRAPH_BASE = "https://graph.facebook.com"
WHATSAPP_GRAPH_VERSION = "v21.0"
WHATSAPP_FAKE_GRAPH = os.environ.get("WHATSAPP_FAKE_GRAPH", "false").lower() == "true"

# Respostas automáticas (E5). A chave só vem do ambiente.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ASSISTANT_MODEL = os.environ.get("ASSISTANT_MODEL", "claude-opus-5-5")
ASSISTANT_FAKE = os.environ.get("ASSISTANT_FAKE", "false").lower() == "true"
ASSISTANT_DEBOUNCE_SECONDS = 4
ASSISTANT_MAX_TOOL_ROUNDS = 4
ASSISTANT_REQUEST_TIMEOUT = 20
ASSISTANT_DEADLINE_SECONDS = 60
ASSISTANT_MAX_REPLY_CHARS = 1000
ASSISTANT_RATE_LIMIT_PER_HOUR = 20
TRANSCRIPTION_MAX_SECONDS = 120
WHISPER_MODEL = os.environ.get("WHISPER_MODEL") or "small"
WHISPER_DOWNLOAD_ROOT = os.environ.get("WHISPER_DOWNLOAD_ROOT") or None

CELERY_BROKER_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_ROUTES = {"apps.assistant.tasks.transcribe_message": {"queue": "transcription"}}
CELERY_BEAT_SCHEDULE = {
    "whatsapp-requeue-stale": {
        "task": "apps.whatsapp.tasks.requeue_stale",
        "schedule": 60.0,
    },
    "whatsapp-sweep-conversations": {
        "task": "apps.whatsapp.tasks.sweep_conversations",
        "schedule": 60.0,
    },
    "reservations-sweep": {
        "task": "reservations.sweep",
        "schedule": 60.0,
    },
}
