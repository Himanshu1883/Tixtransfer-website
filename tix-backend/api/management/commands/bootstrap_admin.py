"""Explicit local setup: credential files do not create users on app startup."""
from pathlib import Path
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from dotenv import dotenv_values
from api.models import User


class Command(BaseCommand):
    help = 'Create the first dashboard administrator from an ignored .env.admin file.'
    requires_migrations_checks = True

    def add_arguments(self, parser):
        parser.add_argument('--credentials', help='Path to .env.admin; defaults to backend then repository root.')
        parser.add_argument('--reset-password', action='store_true', help='Explicitly replace the password of an existing active administrator.')

    def handle(self, *args, **options):
        if '1box' in str(settings.DATABASES['default']['NAME']).lower():
            raise CommandError('Use the Tixtransfer database, not the original 1box database.')
        candidates = ([Path(options['credentials']).expanduser()] if options['credentials'] else
            [settings.BASE_DIR / '.env.admin', settings.BASE_DIR.parent / '.env.admin'])
        path = next((candidate for candidate in candidates if candidate.is_file()), None)
        if path is None:
            raise CommandError('No .env.admin found. Set ADMIN_EMAIL and ADMIN_PASSWORD in the backend or repository root, or use --credentials.')
        credentials = dotenv_values(path, interpolate=False)
        email = (credentials.get('ADMIN_EMAIL') or '').strip().lower()
        password = credentials.get('ADMIN_PASSWORD') or ''
        try:
            validate_email(email)
        except ValidationError:
            raise CommandError('ADMIN_EMAIL must be a valid email address.') from None
        if not password:
            raise CommandError('ADMIN_PASSWORD must not be empty.')
        with transaction.atomic():
            user = User.objects.select_for_update().filter(email__iexact=email).first()
            if user:
                if not user.is_admin:
                    raise CommandError('This email already belongs to an inactive or non-admin account. No account was changed.')
                if options['reset_password']:
                    user.set_password(password)
                    user.save(update_fields=['password', 'updated_at'])
                    self.stdout.write(self.style.SUCCESS(f'Updated administrator password for {email}.'))
                elif not user.check_password(password):
                    raise CommandError('The file password does not match the existing account. Use --reset-password only if you intend to replace it.')
                else:
                    self.stdout.write(self.style.SUCCESS(f'Administrator {email} is already ready.'))
                return
            call_command('create_admin', email=email, password=password,
                name=credentials.get('ADMIN_NAME') or 'Admin', stdout=self.stdout)
