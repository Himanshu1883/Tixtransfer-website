"""Attachments are stored on the message as references and read when it is sent, so the log
never holds file contents and a retry attaches the same files."""

from __future__ import annotations

from pathlib import Path


class AttachmentMissing(Exception):
    """The referenced file can't be read any more; the message fails with this as its reason."""


def ticket_file(file) -> dict:
    return {'kind': 'ticket_file', 'id': file.pk}


def resolve(ref: dict) -> tuple[str, bytes, str]:
    """(file name, content, MIME type) for one reference."""
    if ref.get('kind') == 'ticket_file':
        from checkout.models import BookingTicketFile
        from checkout.supplier_webhooks import open_file

        file = BookingTicketFile.objects.filter(pk=ref.get('id')).first()
        if file is None or not file.path:
            raise AttachmentMissing(f'Ticket file {ref.get("id")} is no longer available.')
        with open_file(file) as handle:
            return file.file_name or Path(file.path).name, handle.read(), file.mime_type
    raise AttachmentMissing(f'Unknown attachment type {ref.get("kind")!r}.')
