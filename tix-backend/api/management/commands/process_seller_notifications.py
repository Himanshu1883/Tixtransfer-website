from notifications.management.commands.process_email_outbox import Command as OutboxCommand


class Command(OutboxCommand):
    help = 'Old name of process_email_outbox (seller application emails are in the email outbox now).'
