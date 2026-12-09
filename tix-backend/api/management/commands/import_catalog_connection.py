from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from api.models import ApiConnection


class Command(BaseCommand):
    help = 'One-time import of existing environment credentials into the database; never overwrites an existing connection.'

    def handle(self, *args, **options):
        if ApiConnection.objects.filter(key='seatsbrokers').exists():
            self.stdout.write('Connection already exists; no changes made.')
            return
        token = settings.SEATSBROKERS_API_TOKEN
        if not token:
            raise CommandError('No legacy token found. Configure the connection in Admin > Advanced > Config.')
        connection = ApiConnection(key='seatsbrokers', base_url=settings.SEATSBROKERS_API_BASE_URL)
        connection.set_token(token)
        connection.save()
        self.stdout.write('Catalog connection imported. Credentials are now read from the database.')
