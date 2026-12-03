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
