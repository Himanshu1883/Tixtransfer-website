"""Seller application emails (applicant receipt + admin alert). They are saved in the email
outbox with the application, then delivered after commit by a small worker pool so SMTP never
delays the response; a failure never undoes a saved application and is retried by the outbox."""
import logging
from concurrent.futures import ThreadPoolExecutor
from django.conf import settings
from django.db import close_old_connections
from notifications.models import EmailMessage
from notifications.services import deliver, send, send_later, team_recipients

logger = logging.getLogger(__name__)
_email_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="seller-email")
KEYS = {'applicant': 'seller_application.receipt', 'admin': 'seller_application.admin_alert'}


def _message_args(application, kind):
    arabic = kind == 'applicant' and application.locale == 'ar'
    origin = getattr(settings, 'PUBLIC_API_BASE_URL', '').rstrip('/')
    context = {'application': application, 'is_admin': kind == 'admin', 'arabic': arabic,
               'admin_url': f"{origin}/admin/seller-applications/{application.pk}/" if origin else ""}
    return {'context': context, 'from_email': settings.SELLER_APPLICATION_FROM_EMAIL,
            'locale': 'ar' if arabic else 'en', 'seller_application': application}


def queue_notifications(application):
    """Save both emails with the application (same transaction); nothing is sent yet."""
    recipients = [('applicant', [application.email]),
                  ('admin', team_recipients(KEYS['admin'], [settings.SELLER_APPLICATION_ADMIN_EMAIL]))]
    for kind, to in recipients:
        if to:
            send(KEYS[kind], to, deliver_now=False,
                 idempotency_key=f'seller_application:{application.pk}:{kind}', **_message_args(application, kind))


def send_decision(application):
    """Tell the applicant the application was approved or not (never the internal note)."""
    key = {'approved': 'seller_application.approved', 'rejected': 'seller_application.rejected'}.get(application.status)
    if key:
        send_later(key, [application.email], context={'application': application}, seller_application=application,
                   idempotency_key=f'seller_application:{application.pk}:{application.status}')


def deliver_application_notifications(application_id):
    """Deliver the application's emails that haven't gone yet (also the admin "Retry" button)."""
    unsent = EmailMessage.objects.filter(seller_application_id=application_id, key__in=KEYS.values(),
                                         status__in=(*EmailMessage.PENDING_STATUSES, EmailMessage.STATUS_FAILED))
    for message in unsent:
        if not message.can_retry:
            continue
        try:
            deliver(message)
        except Exception:
            logger.exception('Seller application email %s requires retry', message.pk)


def rerender(message, to, requested_by):
    """Resend from /admin: build the email again from the application."""
    application = message.seller_application
    if application is None:
        return None
    kind = 'admin' if message.key == KEYS['admin'] else 'applicant'
    return send(message.key, to, resend_of=message, requested_by=requested_by, **_message_args(application, kind))


def schedule_application_notifications(application_id):
    """Called after commit; the saved emails are the retry source if a worker exits."""
    if not settings.SELLER_APPLICATION_EMAIL_BACKGROUND:
        deliver_application_notifications(application_id)
        return

    def run():
        close_old_connections()
        try:
            deliver_application_notifications(application_id)
        finally:
            close_old_connections()

    try:
        _email_workers.submit(run)
    except Exception:
        logger.exception('Seller application %s emails remain queued for the retry worker', application_id)
