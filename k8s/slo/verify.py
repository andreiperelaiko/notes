"""Run locally against a forwarded VictoriaMetrics; save raw verification evidence."""
import argparse
import json
import math
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
p=argparse.ArgumentParser()
p.add_argument('--vm',default='http://127.0.0.1:8428')
p.add_argument('--out',default='verification.json')
a=p.parse_args()
config=json.loads(Path(__file__).with_name('queries.json').read_text())
queries={'targets':'up{job="kubernetes-pods"}', **config['sli_5m'],
         'good_minute':'notes:slo_good_minute', 'sla_minute':'notes:sla_good_minute',
         'probe_latest':'notes_probe_success{namespace="notes"}',
         'buckets':'http_request_duration_seconds_bucket{namespace="notes",app="backend",le="0.5"}'}
results={}
for name,q in queries.items():
 with urlopen(a.vm+'/api/v1/query?'+urlencode({'query':q}),timeout=10) as r:
  results[name]=json.load(r)
Path(a.out).write_text(json.dumps({'timestamp':time.time(),'results':results},indent=2))
for name in ('availability','latency','writes','probe'):
 rows=results[name]['data']['result']
 assert rows, f'{name}: no series'
 assert all(math.isfinite(float(row['value'][1])) for row in rows),f'{name}: nonfinite'
assert results['buckets']['data']['result'], 'missing 500ms histogram bucket'
assert results['good_minute']['data']['result'], 'recording rule absent'
print('SLI expressions, histogram bucket, probe and recording rules verified')
