from django.apps import AppConfig


class ConfigurationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.configuration"
    label = "configuration"

    def ready(self):
        # Each area registers itself in AREAS when its module is imported.
        from apps.configuration.areas import hours, knowledge, menu, rules  # noqa: F401
