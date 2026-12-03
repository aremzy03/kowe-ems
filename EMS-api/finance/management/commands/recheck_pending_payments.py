"""Run the scheduled Paystack re-check now, for every school (item 10i)."""

from django.core.management.base import BaseCommand

from finance.tasks import recheck_pending_online_payments


class Command(BaseCommand):
    help = 'Ask Paystack about online payments pending for over an hour, in every school.'

    def handle(self, *args, **options):
        summary = recheck_pending_online_payments()
        if not summary:
            self.stdout.write('Nothing pending for over an hour.')
        for schema, counts in summary.items():
            self.stdout.write(f'{schema}: {counts}')
