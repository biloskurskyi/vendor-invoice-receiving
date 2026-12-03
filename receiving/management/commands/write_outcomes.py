import json

from django.conf import settings
from django.core.management.base import BaseCommand

from receiving.outcomes import build_outcomes

OUTCOMES_FILE = settings.BASE_DIR / 'results' / 'outcomes.json'


class Command(BaseCommand):
    help = 'Submit the 12 sample invoices to the data as shipped and write results/outcomes.json. The database is not changed.'

    def handle(self, *args, **options):
        outcomes = build_outcomes()
        OUTCOMES_FILE.parent.mkdir(exist_ok=True)
        OUTCOMES_FILE.write_text(json.dumps(outcomes, indent=2) + '\n', encoding='utf-8')
        received = [invoice['file'] for invoice in outcomes['invoices'] if invoice['received_lines']]
        self.stdout.write(f'{OUTCOMES_FILE}: {len(outcomes["invoices"])} invoices, received {", ".join(received)}.')
