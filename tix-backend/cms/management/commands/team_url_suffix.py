from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from cms.models import SitePage
from cms.pages.team_url_suffix import update_team_url_suffix

class Command(BaseCommand):
    help = 'Add or remove a suffix on team storefront URLs, preserving previous URLs.'
    def add_arguments(self, parser):
        parser.add_argument('--all', action='store_true')
        parser.add_argument('--skip-conflicts', action='store_true', help='Keep conflicting pages unchanged and update the remaining teams.')
        parser.add_argument('--slug')
        parser.add_argument('--action', choices=['add','remove'], default='add')
        parser.add_argument('--suffix', default='-tickets')
    def handle(self,*args,**options):
        if bool(options['all']) == bool(options['slug']):
            raise CommandError('Choose --all or --slug.')
        pages=SitePage.objects.filter(page_type='entity_detail',extra__entity_kind='team')
        if options['slug']:
            pages=pages.filter(slug=options['slug'])
            if not pages.exists():
                raise CommandError('Team CMS page not found.')
        try:
            skipped=[]
            count=update_team_url_suffix(pages,options['suffix'],options['action'],skip_conflicts=options['skip_conflicts'],skipped=skipped)
        except ValidationError as error:
            raise CommandError('; '.join(error.messages)) from error
        for message in skipped:
            self.stdout.write(self.style.WARNING('Skipped ' + message))
        self.stdout.write(self.style.SUCCESS(f'Updated {count} team URLs.'))
