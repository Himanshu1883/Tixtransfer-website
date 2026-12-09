from django.core.management.base import BaseCommand, CommandError
from cms.editorial import EditorialError
from cms.translation_provider import translate_job


class Command(BaseCommand):
    help = 'Generate one queued Arabic draft using the explicitly configured provider. Never publishes.'

    def add_arguments(self, parser):
        parser.add_argument('job_id', type=int)

    def handle(self, *args, **options):
        try:
            job = translate_job(options['job_id'])
        except EditorialError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f'Translation {job.pk}: {job.status}; attempts {job.attempts}/3. Human review required.')
