"""Send, deliver, retry, resend and cancel emails through the outbox (EmailMessage).

``send`` saves the rendered email and delivers it straight away, the way the senders worked
before (they already run after their own commit, in a background thread or in a job). A failed
delivery is not lost: ``process_email_outbox`` (also run by ``process_bookings`` every minute)
retries it with backoff, and admins see it under Emails → Failed.
"""

from __future__ import annotations

import logging
import smtplib
import socket
import threading
from datetime import timedelta
from importlib import import_module

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.db.models import Q
from django.dispatch import Signal
from django.utils import timezone

from notifications import registry
from notifications.attachments import AttachmentMissing, resolve
from notifications.content import Content, build, current_content, render
from notifications.models import EmailAction, EmailMessage, EmailTypeSetting, split_addresses
from notifications.samples import sample_context

logger = logging.getLogger(__name__)

# Sent after every delivery attempt, with ``message``. The owners of linked records listen
# (checkout: order history, tickets delivery state).
status_changed = Signal()

MASK = '••••••'
LINK_FIELDS = ('booking', 'cart', 'user', 'seller_application', 'listing')
# A brand-new queued row belongs to the sender delivering it; the job leaves it alone this long.
SENDER_GRACE = timedelta(minutes=1)


def send(key: str, to, *, context: dict | None = None, locale: str = 'en', subject: str | None = None,
         text: str = '', html: str = '', from_email: str | None = None, reply_to=(), cc=(), bcc=(),
         attachments=(), secret: str = '', idempotency_key: str | None = None, deliver_now: bool = True,
         raise_errors: bool = False, requested_by: str = '', resend_of: EmailMessage | None = None,
         ref: str = '', is_test: bool = False, **links) -> EmailMessage:
    """Render and save one email, then deliver it (unless ``deliver_now=False``).

    The subject, text and HTML come from the email's template (notifications.content) rendered
    with ``context``; a caller that already has the content (a resend) passes
    ``subject`` / ``text`` / ``html`` instead. ``secret`` (a one-time code) is masked in the stored
    copy. A failed delivery raises only with ``raise_errors``. With an ``idempotency_key`` that was
    already used, the existing message is returned and nothing is sent. An email switched off in
    Admin is logged as cancelled and not sent. ``links``: booking, cart, user, seller_application,
    listing."""
    email_type = registry.get(key)  # unknown key → KeyError: every email must be registered
    recipients = [address for address in (to if isinstance(to, (list, tuple)) else [to]) if address]
    if not recipients:
        raise ValueError(f'No recipient for {key}.')
    if idempotency_key:
        existing = EmailMessage.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing
    version = None
    if subject is None:
        subject, text, html, version = build(key, context or {})
    setting = type_setting(key)
    switched_off = (setting is not None and not setting.enabled and email_type.can_disable
                    and not is_test and resend_of is None)
    if setting and setting.bcc and resend_of is None and not is_test:
        # Admin → Emails → Templates: e.g. the sales team copied on every abandoned-cart reminder.
        bcc = list(dict.fromkeys([*bcc, *split_addresses(setting.bcc)]))
    fields = {
        'key': key, 'to': ', '.join(recipients), 'cc': ', '.join(cc), 'bcc': ', '.join(bcc),
        'reply_to': setting.reply_to if setting and setting.reply_to else ', '.join(reply_to),
        'from_email': (setting.from_email if setting and setting.from_email else from_email) or settings.DEFAULT_FROM_EMAIL,
        'subject': subject[:500], 'text_body': text.replace(secret, MASK) if secret else text,
        'html_body': html.replace(secret, MASK) if secret else html, 'attachments': list(attachments),
        'locale': locale or 'en', 'masked': bool(secret), 'idempotency_key': idempotency_key,
        'requested_by': requested_by, 'resend_of': resend_of, 'ref': ref, 'is_test': is_test,
        'template_version': version,
    }
    if switched_off:
        fields.update(status=EmailMessage.STATUS_CANCELLED, last_error='Switched off in Admin → Emails → Templates.')
    try:
        with transaction.atomic():
            message = EmailMessage.objects.create(**fields, **links)
    except IntegrityError:
        existing = EmailMessage.objects.filter(idempotency_key=idempotency_key).first() if idempotency_key else None
        if existing is None:
            raise
        return existing
    if deliver_now and not switched_off:
        deliver(message, content=(text, html) if secret else None, raise_errors=raise_errors)
    return message


def send_later(key: str, to, **kwargs) -> EmailMessage:
    """Like ``send``, but delivered after the surrounding transaction commits, in a background
    thread so the request (or webhook) doesn't wait for the mail server; inline when
    EMAIL_SEND_IN_BACKGROUND is off (tests). If the thread dies, the outbox job sends it."""
    message = send(key, to, deliver_now=False, **kwargs)
    if message.status not in EmailMessage.PENDING_STATUSES:  # switched off, or already sent (idempotency)
        return message
    pk = message.pk

    def run() -> None:
        try:
            deliver(pk)
        except Exception:  # noqa: BLE001 — recorded on the row; the outbox retries
            logger.exception('email %s failed in the background', pk)
        finally:
            close_old_connections()

    if getattr(settings, 'EMAIL_SEND_IN_BACKGROUND', True):
        transaction.on_commit(lambda: threading.Thread(target=run, daemon=True).start())
    else:
        transaction.on_commit(lambda: deliver(pk))
    return message


def type_setting(key: str) -> EmailTypeSetting | None:
    return EmailTypeSetting.objects.filter(key=key).first()


def send_test(key: str, to: str, actor, *, content: Content | None = None) -> EmailMessage:
    """From Admin → Emails: the email with made-up sample data (``content``: an unsaved draft),
    subject marked [Test], linked to no record."""
    content = content or current_content(key)
    subject, text, html = render(content, sample_context(key, getattr(actor, 'email', '')))
    return send(key, [to], subject=f'[Test] {subject}', text=text, html=html,
                requested_by=getattr(actor, 'email', ''), is_test=True)


def team_recipients(key: str, fallback=()) -> list[str]:
    """Who gets a team email: the list saved in Admin → Emails → Templates, else ``fallback``
    (the server setting, e.g. ORDER_ALERT_EMAIL)."""
    setting = type_setting(key)
    if setting and setting.recipients.strip():
        return split_addresses(setting.recipients)
    return [address for address in fallback if address]


def deliver(message: EmailMessage | int, *, content: tuple[str, str] | None = None, raise_errors: bool = False,
            only_if_due: bool = False) -> bool:
    """One delivery attempt. True when the mail server accepted the message (now or before).

    ``content`` replaces the stored (masked) text and HTML. ``only_if_due`` (the outbox job)
    skips a message another process is sending or that isn't due yet."""
    pk = message.pk if isinstance(message, EmailMessage) else message
    error = None
    with transaction.atomic():
        rows = EmailMessage.objects.select_for_update(
            skip_locked=only_if_due and connection.features.has_select_for_update_skip_locked)
        row = rows.filter(pk=pk).first()
        if row is None:
            return False
        if row.status == EmailMessage.STATUS_SENT:
            return True
        if row.status == EmailMessage.STATUS_CANCELLED:
            return False
        if only_if_due and (row.status not in EmailMessage.PENDING_STATUSES or row.masked
                            or (row.next_attempt_at and row.next_attempt_at > timezone.now())):
            return False
        text, html = content or (row.text_body, row.html_body)
        row.attempts += 1
        try:
            email = _build(row, text, html)
            if email.send(fail_silently=False) != 1:
                raise RuntimeError('The email backend did not accept the message.')
        except Exception as exc:  # noqa: BLE001 — recorded on the row and retried
            error = exc
            row.last_error = describe(exc)
            # Mail-server errors can echo credentials or addresses: log the safe reason only. Other
            # errors (template, attachment) are bugs and keep their traceback.
            logger.warning('email %s (%s) failed: %s', row.pk, row.key, row.last_error,
                           exc_info=not isinstance(exc, (smtplib.SMTPException, OSError)))
            if row.masked or row.attempts >= max_attempts():
                row.status, row.next_attempt_at = EmailMessage.STATUS_FAILED, None
            else:
                row.status, row.next_attempt_at = EmailMessage.STATUS_RETRYING, timezone.now() + backoff(row.attempts)
        else:
            row.status, row.sent_at, row.last_error, row.next_attempt_at = (
                EmailMessage.STATUS_SENT, timezone.now(), '', None)
            row.redirected_to = getattr(settings, 'EMAIL_TEST_RECIPIENT', '') or ''
        row.save(update_fields=['status', 'attempts', 'last_error', 'next_attempt_at', 'sent_at',
                                'redirected_to', 'updated_at'])
    if isinstance(message, EmailMessage):
        for field in ('status', 'attempts', 'last_error', 'next_attempt_at', 'sent_at', 'redirected_to'):
            setattr(message, field, getattr(row, field))
    status_changed.send(sender=EmailMessage, message=row)
    if error is not None and raise_errors:
        raise error
    return error is None


def _build(row: EmailMessage, text: str, html: str) -> EmailMultiAlternatives:
    email = EmailMultiAlternatives(
        subject=row.subject, body=text, from_email=row.from_email, to=row.recipients,
        cc=split_addresses(row.cc), bcc=split_addresses(row.bcc), reply_to=split_addresses(row.reply_to),
    )
    if html:
        email.attach_alternative(html, 'text/html')
    for ref in row.attachments or []:
        email.attach(*resolve(ref))
    return email


def describe(exc: Exception) -> str:
    """A short reason that is safe to show: the error type and the mail server's reply code.
    Never the server's message text, which can echo credentials or personal data (the full
    error is in the server log)."""
    if isinstance(exc, AttachmentMissing):
        return str(exc)[:500]
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        codes = sorted({str(code) for code, _ in exc.recipients.values()})
        return f'The mail server refused the recipient (SMTP {", ".join(codes) or "error"}).'
    if isinstance(exc, smtplib.SMTPResponseException):
        return f'{type(exc).__name__}: the mail server replied {exc.smtp_code}.'
    if isinstance(exc, (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, ConnectionError,
                        TimeoutError, socket.gaierror)):
        return f'{type(exc).__name__}: could not reach the mail server.'
    return f'{type(exc).__name__}: delivery failed. Check the email service configuration.'


def max_attempts() -> int:
    return max(1, int(getattr(settings, 'EMAIL_MAX_ATTEMPTS', 6)))


def backoff(attempts: int) -> timedelta:
    """2, 4, 8, 16, 32 minutes, then hourly."""
    return timedelta(minutes=min(60, 2 ** min(attempts, 6)))


# --------------------------------------------------------------------------------------------
# Outbox job (manage.py process_email_outbox, also run by process_bookings)
# --------------------------------------------------------------------------------------------

def due_ids(now=None, limit: int = 100) -> list[int]:
    now = now or timezone.now()
    return list(
        EmailMessage.objects.filter(status__in=EmailMessage.PENDING_STATUSES, masked=False)
        .filter(Q(next_attempt_at__lte=now) | Q(next_attempt_at__isnull=True, created_at__lte=now - SENDER_GRACE))
        .order_by('created_at', 'pk').values_list('pk', flat=True)[:limit]
    )


def process_due(limit: int = 100) -> tuple[int, int]:
    """Deliver the due messages. Returns (sent, still failing)."""
    sent = failing = 0
    for pk in due_ids(limit=limit):
        if deliver(pk, only_if_due=True):
            sent += 1
        elif EmailMessage.objects.filter(pk=pk, status__in=(EmailMessage.STATUS_RETRYING, EmailMessage.STATUS_FAILED)).exists():
            failing += 1
    return sent, failing


# --------------------------------------------------------------------------------------------
# Admin actions
# --------------------------------------------------------------------------------------------

class ActionRefused(Exception):
    """The action doesn't apply to this message (message is safe to show)."""


def _record(message: EmailMessage, action: str, actor, note: str = '') -> None:
    EmailAction.objects.create(message=message, action=action, actor_id=str(actor.pk),
                               actor_email=getattr(actor, 'email', ''), note=note[:500])


def retry_now(message: EmailMessage, actor) -> bool:
    """Try this message again straight away (one more attempt)."""
    if not message.can_retry:
        raise ActionRefused('This email can’t be retried.')
    _record(message, 'retry', actor)
    return deliver(message)


def schedule_retries(messages, actor) -> int:
    """Hand the messages to the outbox job (next run, within a minute). Returns how many."""
    count = 0
    for message in messages:
        if not message.can_retry:
            continue
        EmailMessage.objects.filter(pk=message.pk).update(
            status=EmailMessage.STATUS_RETRYING, next_attempt_at=timezone.now(), updated_at=timezone.now())
        _record(message, 'retry', actor, 'Queued for the next outbox run.')
        count += 1
    return count


def cancel(messages, actor) -> int:
    count = 0
    for message in messages:
        if not message.can_cancel:
            continue
        EmailMessage.objects.filter(pk=message.pk).update(
            status=EmailMessage.STATUS_CANCELLED, next_attempt_at=None, updated_at=timezone.now())
        _record(message, 'cancel', actor)
        count += 1
    return count


def resend(message: EmailMessage, actor, to: str = '') -> EmailMessage | None:
    """Send the email again as a new message, to its recipients or to ``to``. Snapshot types
    send the stored copy; rerender types are built again by their owner (fresh links, latest
    files)."""
    if not message.can_resend:
        raise ActionRefused('This email can’t be resent.')
    recipients = [to] if to else message.recipients
    email_type = message.type
    if email_type.resend == registry.RERENDER:
        module, name = email_type.rerender.rsplit('.', 1)
        new = getattr(import_module(module), name)(message, recipients, getattr(actor, 'email', ''))
    else:
        new = send(
            message.key, recipients, subject=message.subject, text=message.text_body, html=message.html_body,
            from_email=message.from_email, reply_to=split_addresses(message.reply_to),
            cc=() if to else split_addresses(message.cc), bcc=() if to else split_addresses(message.bcc),
            attachments=message.attachments, locale=message.locale, ref=message.ref, resend_of=message,
            requested_by=getattr(actor, 'email', ''), **links_of(message),
        )
    _record(message, 'resend', actor, f'To {", ".join(recipients)}' + (f' · message #{new.pk}' if new else ''))
    return new


def links_of(message: EmailMessage) -> dict:
    return {name: getattr(message, name) for name in LINK_FIELDS}
