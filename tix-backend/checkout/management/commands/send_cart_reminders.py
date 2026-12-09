from __future__ import annotations

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from checkout.abandoned import STAGE_CUSTOMER, STAGE_INTERNAL, due_carts, internal_alert_recipients, process_cart


class Command(BaseCommand):
    help = (
        'Abandoned-cart emails: internal alert 10 min after a checkout was opened, customer reminder '
        '(with a /go-to-cart link) at 21 min. Dry run unless --send. Recipients follow the settings: '
        'with EMAIL_TEST_RECIPIENT set every email goes only to that address.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--send',
            action='store_true',
            help=(
                'Send the emails. Allowed when CART_ABANDONMENT_EMAILS_ENABLED is true (staging / '
                'production) or EMAIL_TEST_RECIPIENT is set (testing — all mail goes to that address).'
            ),
        )

    def handle(self, *args, **options):
        now = timezone.now()
        test_recipient = settings.EMAIL_TEST_RECIPIENT
        send = options['send'] and (settings.CART_ABANDONMENT_EMAILS_ENABLED or bool(test_recipient))
        if options['send'] and not send:
            self.stdout.write(
                'Email delivery is off (CART_ABANDONMENT_EMAILS_ENABLED is false and no EMAIL_TEST_RECIPIENT); '
                'running a dry run.'
            )
        alerts_to = internal_alert_recipients()
        if send and not test_recipient and not alerts_to:
            raise CommandError('Set CART_ABANDONMENT_ALERT_EMAIL (or the recipients of "Abandoned cart (team)" '
                               'in Admin → Emails) before sending abandoned-cart emails.')

        if not send:
            mode = 'dry run — nothing sent, nothing changed'
        elif test_recipient:
            mode = f'TEST — every email goes only to {test_recipient}'
        else:
            mode = f'live — alerts to {", ".join(alerts_to)}, reminders to customers'
        self.stdout.write(f'Abandoned-cart scan ({mode}).')

        counts: dict[str, int] = {}
        # Both lists are taken before anything is sent, so a cart never gets its internal alert and
        # its customer reminder in the same run (the reminder follows on a later run).
        due = {stage: list(due_carts(stage, now)) for stage in (STAGE_INTERNAL, STAGE_CUSTOMER)}
        for stage, cart_ids in due.items():
            for cart_id in cart_ids:
                try:
                    result = process_cart(cart_id, stage, now, send=send)
                except Exception as exc:  # noqa: BLE001 — one bad cart / SMTP hiccup mustn't stop the run
                    self.stderr.write(f'{stage} email for cart {cart_id} failed: {exc}')
                    continue
                if result:
                    self.stdout.write(f'{stage:8} {cart_id}: {result.action}')
                    counts[result.action] = counts.get(result.action, 0) + 1
        self.stdout.write('Done. ' + (', '.join(f'{n} {action}' for action, n in counts.items()) or 'nothing due.'))
