from django.apps import AppConfig


class StorefrontConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'storefront'

    def ready(self):
        from . import checks  # noqa: F401
        from .jobs import install_receivers
        install_receivers()
