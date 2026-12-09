from django.apps import AppConfig


class CheckoutConfig(AppConfig):
    name = 'checkout'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from checkout.email_hooks import on_email_status
        from notifications.services import status_changed

        status_changed.connect(on_email_status, dispatch_uid='checkout.email_status')
