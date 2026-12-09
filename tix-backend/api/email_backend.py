"""SMTP backend with reliable TLS CA bundle (macOS / minimal Python installs)."""

from __future__ import annotations

import ssl

import certifi
from django.core.mail.backends.smtp import EmailBackend as SmtpEmailBackend


class EmailBackend(SmtpEmailBackend):
    def open(self):
        if self.connection:
            return False
        connection_params = {}
        if self.timeout is not None:
            connection_params['timeout'] = self.timeout
        if self.use_ssl:
            connection_params['context'] = ssl.create_default_context(cafile=certifi.where())
        try:
            self.connection = self.connection_class(self.host, self.port, **connection_params)
        except OSError:
            if not self.fail_silently:
                raise
            return False
        if self.use_tls:
            context = ssl.create_default_context(cafile=certifi.where())
            self.connection.starttls(context=context)
        if self.username and self.password:
            self.connection.login(self.username, self.password)
        return True
