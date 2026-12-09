"""Read-only release check for a saved Arabic API JSON response."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from cms.public_arabic_audit import findings as arabic_findings


class Command(BaseCommand):
    help = 'Report Latin text in public Arabic display fields of a saved API JSON response.'

    def add_arguments(self, parser):
        parser.add_argument('payload')
        parser.add_argument('--fail-on-findings', action='store_true')

    def handle(self, *args, **options):
        try:
            payload = json.loads(Path(options['payload']).read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        findings = arabic_findings(payload)
        self.stdout.write(json.dumps({'findings': findings, 'count': len(findings)}, ensure_ascii=False, indent=2))
        if findings and options['fail_on_findings']:
            raise CommandError(f'{len(findings)} display fields need Arabic review.')
