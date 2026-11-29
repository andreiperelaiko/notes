#!/usr/bin/env python3
"""Один прогон без повторов и подбора результата; сохраняет каждый ответ."""
import argparse
import csv
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

parser = argparse.ArgumentParser()
parser.add_argument('--url', default='http://127.0.0.1:18090')
parser.add_argument('--count', type=int, default=200)
parser.add_argument('--out', default='results')
args = parser.parse_args()
if not 100 <= args.count <= 200:
    parser.error('--count должен быть от 100 до 200')
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
rows = []
counts = Counter()
started = datetime.now(timezone.utc).isoformat()
for i in range(1, args.count + 1):
    row = {'request': i, 'status': '', 'version': '', 'instance': '', 'body': '', 'error': ''}
    try:
        req = Request(args.url.rstrip('/') + '/api/version', headers={'Connection': 'close'})
        with urlopen(req, timeout=10) as response:
            body = response.read().decode()
            data = json.loads(body)
            row.update(status=response.status, version=data['version'], instance=data['instance'], body=body)
            if response.status != 200 or data['version'] not in ('v1', 'v2'):
                raise ValueError('Неожиданный статус или версия')
            if response.headers.get('X-App-Version') != data['version']:
                raise ValueError('Версия в заголовке не совпадает с телом')
        counts[row['version']] += 1
    except Exception as exc:
        row['error'] = str(exc)
    rows.append(row)
with (out / 'requests.csv').open('w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
errors = sum(bool(r['error']) for r in rows)
sigma = math.sqrt(args.count * 0.1 * 0.9)
summary = {'started_utc': started, 'finished_utc': datetime.now(timezone.utc).isoformat(),
           'url': args.url, 'requests': args.count, 'successful': sum(counts.values()), 'errors': errors,
           'counts': {'v1': counts['v1'], 'v2': counts['v2']},
           'percent': {v: round(counts[v] / args.count * 100, 2) for v in ('v1','v2')},
           'expected_counts': {'v1': args.count * 0.9, 'v2': args.count * 0.1},
           'v2_standard_deviation_requests': sigma,
           'v2_z_score': (counts['v2'] - args.count * 0.1) / sigma,
           'weights': {'v1':90, 'v2':10}}
(out / 'distribution.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n')
print(json.dumps(summary, indent=2, ensure_ascii=False))
if errors or not counts['v1'] or not counts['v2']:
    raise SystemExit('Проверка не пройдена: ошибки или нет ответов одной из версий')
