import importlib


def test_debug_is_disabled_when_environment_variable_is_unset(monkeypatch):
    monkeypatch.delenv("DEBUG", raising=False)
    settings = importlib.import_module("config.settings.base")
    settings = importlib.reload(settings)

    assert settings.DEBUG is False