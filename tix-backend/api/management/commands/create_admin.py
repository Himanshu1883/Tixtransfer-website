from django.core.management.base import BaseCommand

from api.models import User


class Command(BaseCommand):
    help = 'Create or update an admin user in the users table (role=1).'

    def add_arguments(self, parser):
        parser.add_argument('--email', required=True)
        parser.add_argument('--password', required=True)
        parser.add_argument('--name', default='Admin')

    def handle(self, *args, **options):
        email = options['email'].strip().lower()
        user, created = User.objects.get_or_create(email=email, defaults={'name': options['name']})
        user.name = options['name']
        user.role = User.ROLE_ADMIN
        user.is_active = True
        user.set_password(options['password'])
        user.save()
        action = 'Created' if created else 'Updated'
        self.stdout.write(self.style.SUCCESS(f'{action} admin user {email}'))
