"""Copy the seller-application notification rows (api.SellerApplicationNotification, removed in
api.0035) into the email log. Their bodies were never stored, so they can't be retried; an
admin uses Resend, which builds the email again from the application."""

from django.conf import settings
from django.db import migrations

KEYS = {'applicant': 'seller_application.receipt', 'admin': 'seller_application.admin_alert'}


def forwards(apps, schema_editor):
    Notification = apps.get_model('api', 'SellerApplicationNotification')
    EmailMessage = apps.get_model('notifications', 'EmailMessage')
    for row in Notification.objects.select_related('application').iterator():
        app = row.application
        subject = (f'New seller application #{app.pk} — review required' if row.kind == 'admin'
                   else 'Thank you for applying to sell with 1BoxOffice')
        message = EmailMessage.objects.create(
            key=KEYS.get(row.kind, 'seller_application.receipt'), to=row.recipient,
            from_email=settings.SELLER_APPLICATION_FROM_EMAIL, subject=subject,
            locale=app.locale if row.kind == 'applicant' else 'en', attempts=row.attempts,
            status='sent' if row.sent_at else 'failed', sent_at=row.sent_at,
            last_error=row.last_error if not row.sent_at else '',
            seller_application=app, idempotency_key=f'seller_application:{app.pk}:{row.kind}',
        )
        # Keep the original time (auto_now_add ignores a value passed to create()).
        EmailMessage.objects.filter(pk=message.pk).update(created_at=row.sent_at or app.created_at)


class Migration(migrations.Migration):

    dependencies = [
        ('notifications', '0001_initial'),
        ('api', '0034_user_address'),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
