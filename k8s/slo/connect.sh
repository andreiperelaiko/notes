#!/usr/bin/env bash
# Run on your laptop. Stop with Ctrl+C when finished.
set -euo pipefail
ssh -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
  -L 127.0.0.1:3000:127.0.0.1:13000 \
  -L 127.0.0.1:8428:127.0.0.1:18428 myserver '
  kubectl port-forward -n monitoring svc/notes-grafana 13000:3000 --address=127.0.0.1 &
  grafana_pid=$!
  kubectl port-forward -n monitoring svc/vm-single-victoria-metrics-single-server 18428:8428 --address=127.0.0.1 &
  vm_pid=$!
  trap "kill $grafana_pid $vm_pid 2>/dev/null || true" EXIT
  wait
'
