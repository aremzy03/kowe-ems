"""Run the nightly clean-up now, or see what it would delete."""

import json

from django.core.management.base import BaseCommand

from platform_admin.retention import run


class Command(BaseCommand):
    help = 'Delete records past their period in the privacy policy (platform_admin/retention.py).'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Count only; delete nothing.')

    def handle(self, *args, **options):
        summary = run(dry_run=options['dry_run'])
        self.stdout.write(json.dumps(summary, indent=2) if summary else 'Nothing to delete.')
