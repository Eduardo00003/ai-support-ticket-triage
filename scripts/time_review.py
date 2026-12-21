"""Record actual human review durations; no synthetic timing results are generated."""
import argparse
import csv
import json
import statistics
import time
from pathlib import Path

from app.models import TicketInput
from app.providers import DemoProvider

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--mode', choices=['baseline', 'assisted'], required=True)
parser.add_argument('--count', type=int, default=20)
parser.add_argument('--output', default='reports/timing.csv')
args = parser.parse_args()
rows = json.loads(Path('data/synthetic_tickets.json').read_text())
if not 1 <= args.count <= len(rows):
    parser.error('--count must be between 1 and 50')
path = Path(args.output)
path.parent.mkdir(parents=True, exist_ok=True)
new_file = not path.exists() or path.stat().st_size == 0
durations = []
with path.open('a', newline='') as stream:
    writer = csv.writer(stream)
    if new_file:
        writer.writerow(['mode', 'ticket_id', 'seconds', 'reviewer_label'])
    for row in rows[:args.count]:
        input('\nPress Enter to reveal the next ticket. ')
        start = time.perf_counter()
        print(row['subject'], '\n', row['description'])
        if args.mode == 'assisted':
            print(json.dumps(DemoProvider().classify(TicketInput(
                subject=row['subject'], description=row['description'])), indent=2))
        label = input('Review the issue, choose troubleshooting steps, then enter your category: ')
        elapsed = time.perf_counter() - start
        writer.writerow([args.mode, row['id'], round(elapsed, 3), label])
        stream.flush()
        durations.append(elapsed)
print(f'{len(durations)} recorded trials; median {statistics.median(durations):.2f} seconds')
