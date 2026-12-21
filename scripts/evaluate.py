"""Score a fixed synthetic fixture. This is not an independent model benchmark."""
import argparse
import json
from pathlib import Path

from app.config import Settings
from app.models import TicketInput, TriageResult
from app.providers import BedrockProvider, DemoProvider


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider', choices=['demo', 'bedrock'], default='demo')
    parser.add_argument('--output', default='reports/evaluation.json')
    args = parser.parse_args()
    settings = Settings()
    provider = DemoProvider() if args.provider == 'demo' else BedrockProvider(settings.model_id, settings.aws_region)
    tickets = json.loads(Path('data/synthetic_tickets.json').read_text())
    results = []
    for row in tickets:
        try:
            prediction = TriageResult.model_validate(provider.classify(TicketInput(
                subject=row['subject'], description=row['description']))).category
            results.append({'id': row['id'], 'expected': row['label'], 'predicted': prediction,
                            'match': prediction == row['label']})
        except Exception as exc:  # noqa: BLE001 -- isolate provider failures and preserve records
            results.append({'id': row['id'], 'match': False, 'error': type(exc).__name__})
    report = {'provider': args.provider, 'dataset': 'synthetic author-labeled fixture; not a held-out benchmark',
              'total': len(results), 'correct': sum(row['match'] for row in results),
              'agreement': sum(row['match'] for row in results) / len(results), 'results': results}
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2) + '\n')
    print(f"{args.provider}: {report['correct']}/{report['total']} ({report['agreement']:.0%}) agreement")


if __name__ == '__main__':
    main()
