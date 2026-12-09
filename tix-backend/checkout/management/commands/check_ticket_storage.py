"""Check that delivered tickets can be stored and are private — run on the server after changing
TICKET_STORAGE / the AWS permissions:

    python manage.py check_ticket_storage

Writes one small test file through the ticket storage, reads it back, checks that it can't be opened
anonymously (S3), and deletes it. Exits non-zero if anything is wrong.
"""

import urllib.error
import urllib.request

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from checkout.supplier_webhooks import ticket_storage


def options_hosts() -> list[str]:
    """Extra public hosts in front of the bucket (CloudFront), e.g. media.1boxoffice.com."""
    return getattr(settings, 'TICKET_PUBLIC_CHECK_HOSTS', [])


_BODY = b'1boxV3 ticket storage check - safe to delete'


class Command(BaseCommand):
    help = 'Write, read and delete a test file in the ticket storage; for S3 also check it is not public.'

    def handle(self, *args, **options):
        storage = ticket_storage()
        if settings.TICKET_STORAGE == 's3':
            where = f's3://{settings.TICKET_S3_BUCKET}/{settings.TICKET_S3_PREFIX}/'
        else:
            where = settings.TICKET_FILES_ROOT
        self.stdout.write(f'Ticket storage: {settings.TICKET_STORAGE} -> {where}')

        try:
            name = storage.save('_storage-check/check.txt', ContentFile(_BODY))
        except Exception as exc:  # noqa: BLE001 — reported to the operator
            raise CommandError(f'Cannot write: {exc}') from exc
        try:
            with storage.open(name, 'rb') as handle:
                if handle.read() != _BODY:
                    raise CommandError('Read back different content.')
            self.stdout.write('  write + read: OK')
            if settings.TICKET_STORAGE == 's3':
                self._check_not_public(name)
        finally:
            try:
                storage.delete(name)
                self.stdout.write('  delete: OK')
            except Exception as exc:  # noqa: BLE001
                self.stderr.write(f'  delete FAILED ({exc}) - remove {name} by hand')
        self.stdout.write(self.style.SUCCESS('Ticket storage is ready.'))

    def _check_not_public(self, name: str) -> None:
        """Neither the plain S3 URL nor the CloudFront in front of the bucket may serve ticket files."""
        key = f'{settings.TICKET_S3_PREFIX}/{name}'
        hosts = [f'{settings.TICKET_S3_BUCKET}.s3.{settings.AWS_S3_REGION_NAME}.amazonaws.com']
        if settings.AWS_S3_CUSTOM_DOMAIN:
            hosts.append(settings.AWS_S3_CUSTOM_DOMAIN)
        hosts += [h.strip() for h in options_hosts() if h.strip()]
        for host in dict.fromkeys(hosts):
            request = urllib.request.Request(f'https://{host}/{key}', headers={'User-Agent': 'ticket-storage-check'})
            try:
                urllib.request.urlopen(request, timeout=15)
            except urllib.error.HTTPError as exc:
                if exc.code in (403, 404):
                    self.stdout.write(f'  anonymous access via {host}: blocked ({exc.code}) - OK')
                    continue
                raise CommandError(f'Unexpected response {exc.code} from {host}.') from exc
            except urllib.error.URLError as exc:
                self.stdout.write(f'  {host}: not reachable ({exc.reason}) - skipped')
                continue
            raise CommandError(f'Ticket files are PUBLICLY readable via {host} - add the bucket-policy Deny '
                               f'for {settings.TICKET_S3_PREFIX}/* before using S3 for tickets.')
