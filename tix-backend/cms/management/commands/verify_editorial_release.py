import json
from django.core.management.base import BaseCommand, CommandError
from api.models import User
from cms.seo_operations import verify_revision
from cms.editorial import EditorialError


class Command(BaseCommand):
    help = 'Check live title, canonical, language, robots and hreflang; record mismatches as issues.'

    def add_arguments(self, parser):
        parser.add_argument('revision', type=int)
        parser.add_argument('--actor-id', required=True)

    def handle(self, *args, **options):
        actor = User.objects.filter(pk=options['actor_id']).first()
        if actor is None:
            raise CommandError('Unknown actor.')
        try:
            result = verify_revision(options['revision'], actor)
        except EditorialError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
        if not result['passed']:
            raise CommandError('Live metadata verification failed. Review the recorded issue.')
