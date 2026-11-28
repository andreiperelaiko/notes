"""Run on myserver. Faults only affect explicitly tagged synthetic requests."""
import argparse
import concurrent.futures
import json
import subprocess
import time
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument('mode', choices=['healthy', 'degraded', 'recover', 'load'])
parser.add_argument('--seconds', type=int, default=90)
parser.add_argument('--url', default='http://127.0.0.1:18080')
a = parser.parse_args()
if a.mode != 'load':
    mode = {'delay_seconds': .8, 'error_rate': .35} if a.mode == 'degraded' else {}
    pods = subprocess.check_output(['kubectl', 'get', 'pods', '-n', 'notes', '-l', 'app=backend', '-o', 'json'], text=True)
    for pod in json.loads(pods)['items']:
        subprocess.run(['kubectl', 'exec', '-n', 'notes', pod['metadata']['name'], '-c', 'backend', '--',
                        'python', '-c', 'from pathlib import Path; import sys; Path("/tmp/notes-demo.json").write_text(sys.argv[1])',
                        json.dumps(mode)], check=True)
    print(json.dumps({'mode': a.mode, 'timestamp': time.time()}), flush=True)
else:
    end = time.monotonic() + a.seconds
    def worker():
        n = 0
        while time.monotonic() < end:
            req = urllib.request.Request(a.url+'/api/notes', headers={'X-SLO-Demo':'1'})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    r.read()
            except Exception:
                pass
            n += 1
            time.sleep(.25)
        return n
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        print('requests', sum(pool.map(lambda _: worker(), range(3))))
