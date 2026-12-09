"""Test-recipient email backend: every email goes to ``EMAIL_TEST_RECIPIENT`` and nobody else.

Enabled by setting ``EMAIL_TEST_RECIPIENT`` (local / test environments). It wraps the real backend
(``EMAIL_DELIVERY_BACKEND``, e.g. SocketLabs SMTP), so mail is genuinely delivered — but To / Cc /
Bcc are replaced by the test address, the subject says who it was meant for, and the original
recipients are kept in an ``X-Original-Recipients`` header. On staging / production the variable
is not set and this backend isn't used at all.
"""

from __future__ import annotations

from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend


class TestRecipientEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        self.inner = get_connection(settings.EMAIL_DELIVERY_BACKEND, fail_silently=fail_silently, **kwargs)

    def open(self):
        return self.inner.open()

    def close(self):
        return self.inner.close()

    def send_messages(self, email_messages):
        recipient = settings.EMAIL_TEST_RECIPIENT
        for message in email_messages:
            original = [*message.to, *message.cc, *message.bcc]
            message.to, message.cc, message.bcc = [recipient], [], []
            if hasattr(message, 'reply_to'):
                message.reply_to = []
            message.extra_headers = {**message.extra_headers, 'X-Original-Recipients': ', '.join(original)}
            message.subject = f"[TEST → {', '.join(original) or 'no recipient'}] {message.subject}"
        return self.inner.send_messages(email_messages)
