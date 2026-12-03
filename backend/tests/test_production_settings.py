import importlib
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured


@pytest.mark.parametrize(
    "secret_key,database_password,debug",
    [
        ("", "database-secret", "false"),
        ("production-secret", "", "false"),
        ("production-secret", "database-secret", "true"),
    ],
)
def test_production_settings_reject_missing_secrets_or_debug(
    monkeypatch, secret_key, database_password, debug
):
    monkeypatch.setenv("SECRET_KEY", secret_key)
    monkeypatch.setenv("DB_PASSWORD", database_password)
    monkeypatch.setenv("DEBUG", debug)
    sys.modules.pop("config.settings.production", None)

    with pytest.raises(ImproperlyConfigured):
        importlib.import_module("config.settings.production")


PRODUCTION_ENV = {
    "SECRET_KEY": "production-secret",
    "DB_PASSWORD": "database-secret",
    "DEBUG": "false",
    "ALLOWED_HOSTS": "app.example.com,api.example.com",
    "FRONTEND_URL": "https://app.example.com",
    "REDIS_URL": "redis://cache:6379/0",
}


def load_production(monkeypatch, **overrides):
    for key, value in {**PRODUCTION_ENV, **overrides}.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    sys.modules.pop("config.settings.production", None)
    return importlib.import_module("config.settings.production")


def test_production_settings_load_hosts_and_origins_from_environment(monkeypatch):
    production = load_production(monkeypatch)

    assert production.ALLOWED_HOSTS == ["app.example.com", "api.example.com"]
    assert production.CSRF_TRUSTED_ORIGINS == ["https://app.example.com"]
    assert production.CACHES["default"]["LOCATION"] == "redis://cache:6379/0"


@pytest.mark.parametrize(
    "overrides",
    [
        {"ALLOWED_HOSTS": None},
        {"ALLOWED_HOSTS": ""},
        {"FRONTEND_URL": None},
        {"FRONTEND_URL": "http://app.example.com"},
        {"FRONTEND_URL": "https://localhost:5173"},
        {"REDIS_URL": None},
    ],
)
def test_production_settings_reject_unsafe_hosts_links_or_cache(monkeypatch, overrides):
    with pytest.raises(ImproperlyConfigured):
        load_production(monkeypatch, **overrides)


def test_production_settings_trust_proxy_ssl_header_only_when_enabled(monkeypatch):
    assert load_production(monkeypatch).SECURE_PROXY_SSL_HEADER is None
    assert load_production(monkeypatch, NUM_PROXIES="1").SECURE_PROXY_SSL_HEADER == (
        "HTTP_X_FORWARDED_PROTO", "https"
    )
    assert load_production(monkeypatch, NUM_PROXIES="1").REST_FRAMEWORK["NUM_PROXIES"] == 1


@pytest.mark.parametrize("entry_point", ["config.wsgi", "config.asgi"])
def test_server_entry_points_default_to_fail_closed_production_settings(entry_point):
    import os
    import subprocess
    from pathlib import Path

    env = {k: v for k, v in os.environ.items()
           if k not in {"DJANGO_SETTINGS_MODULE", "SECRET_KEY"}}
    result = subprocess.run(
        [sys.executable, "-c", f"import {entry_point}"],
        cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True,
    )

    assert result.returncode != 0
    assert "SECRET_KEY must be configured for production" in result.stderr
