from django.core.management.base import BaseCommand
from cms.meta_import_jobs import run_jobs


class Command(BaseCommand):
    help = 'Process durable metadata import validation and publication jobs.'
    # Started per upload; skipping Django's full system checks saves ~4 s per job.
    requires_system_checks = []

    def handle(self, *args, **options):
        run_jobs()
