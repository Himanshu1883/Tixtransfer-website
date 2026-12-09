import json
from django.core.management.base import BaseCommand, CommandError
from cms.deployment_checks import deployment_report

class Command(BaseCommand):
    help = 'Read-only SEO deployment preflight; never migrates, publishes or contacts providers.'
    def handle(self, *args, **options):
        result = deployment_report()
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
        if not result['technical_passed']:
            raise CommandError('Technical deployment checks failed. Review the findings above.')
