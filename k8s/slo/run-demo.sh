#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p evidence
: > evidence/phases.jsonl
# This forward is local to myserver; no public port is opened.
kubectl port-forward -n notes svc/frontend 18080:80 >evidence/frontend-forward.log 2>&1 &
forward_pid=$!
cleanup() {
  python3 demo.py recover || true
  kill "$forward_pid" 2>/dev/null || true
}
trap cleanup EXIT INT TERM
for i in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:18080/api/health >/dev/null; then break; fi
  sleep 1
done
python3 demo.py healthy | tee -a evidence/phases.jsonl
python3 demo.py load --seconds "${HEALTHY_SECONDS:-120}"
python3 demo.py degraded | tee -a evidence/phases.jsonl
python3 demo.py load --seconds "${DEGRADED_SECONDS:-120}"
python3 demo.py recover | tee -a evidence/phases.jsonl
# Five-minute rolling windows need time to clear the degraded samples.
python3 demo.py load --seconds "${RECOVERY_SECONDS:-330}"
