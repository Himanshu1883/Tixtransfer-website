"""Populate missing team section images using the existing CMS S3 library."""
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from django.db import connections
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from cms.models import SitePage
from cms.tournament_web_images import run_import
from cms.team_web_images import discovery, is_placeholder

class Command(BaseCommand):
    help = 'Populate missing team images; preserves existing images and admin edits. Safe to rerun.'
    def add_arguments(self, parser):
        parser.add_argument('--slug')
        parser.add_argument('--all', action='store_true')
        parser.add_argument('--workers', type=int, default=3, choices=range(1,5))
        parser.add_argument('--query', action='append', default=[])
        parser.add_argument('--max-images', type=int, default=8, help='Distinct photo pool per team, rotated across sections.')
        parser.add_argument('--report', default='/tmp/team-image-report.json')
        parser.add_argument('--dry-run', action='store_true')
    def handle(self, *args, **options):
        if bool(options['all']) == bool(options['slug']):
            raise CommandError('Choose --all or --slug.')
        if options['max_images'] < 2:
            raise CommandError('--max-images must be at least 2.')
        pages=SitePage.objects.filter(page_type='entity_detail',extra__entity_kind='team').order_by('pk')
        if options['slug']:
            slug=options['slug']
            pages=pages.filter(slug=slug) if pages.filter(slug=slug).exists() else pages.filter(slug=slug.removesuffix('-tickets'))
            if not pages.exists(): raise CommandError('Team CMS page not found.')
        reports=[]
        report=Path(options['report'])
        def import_page(page):
            try:
                if is_placeholder(page):
                    return [{'slug':page.slug,'updated':[],'missing':[],'skipped':'Placeholder or unverified team identity'}]
                queries,relevant=discovery(page)
                return run_import(slug=page.slug,entity_kind='team',image_queries=options['query'] or queries,image_filter=relevant,max_images=options['max_images'],report_path=str(report)+'.'+page.slug,dry_run=options['dry_run'],stdout=self.stdout)
            except Exception as exc:
                self.stderr.write(f'{page.slug}: {type(exc).__name__}; continuing with next team')
                return [{'slug':page.slug,'updated':[],'missing':[],'error':type(exc).__name__}]
            finally:
                connections.close_all()
        # Web fetches retain their shared rate-limit lock; only S3 writes and
        # independent team database updates overlap. No catalog API requests.
        with ThreadPoolExecutor(max_workers=options['workers']) as pool:
            jobs=[pool.submit(import_page,page) for page in pages]
            for job in as_completed(jobs):
                reports.extend(job.result())
                report.write_text(json.dumps(reports,indent=2))
        report.write_text(json.dumps(reports,indent=2))
        report.write_text(json.dumps(reports,indent=2))
        self.stdout.write(f"Updated {sum(len(r['updated']) for r in reports)} sections; missing {sum(len(r['missing']) for r in reports)}. Report: {report}")
