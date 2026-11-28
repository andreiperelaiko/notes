#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
eval "$(minikube docker-env)"
docker build -t notes-backend:1.3.0 backend
docker build -t notes-prober:1.0.0 prober
kubectl patch configmap notes-config -n notes --type merge -p '{"data":{"METRICS_PORT":"9100","LOG_LEVEL":"INFO"}}'
kubectl apply -f k8s/04-backend.yaml
helm repo add vm https://victoriametrics.github.io/helm-charts/ --force-update
helm repo update
helm upgrade --install vm-single vm/victoria-metrics-single --version 0.49.1 \
  -n monitoring --create-namespace -f k8s/monitoring/vm-single-values.yaml --wait
kubectl apply -f k8s/slo/10-prober.yaml
kubectl apply -f k8s/slo/20-rules.yaml
kubectl apply -f k8s/slo/30-grafana.yaml
kubectl rollout status deployment/backend -n notes
kubectl rollout status deployment/notes-prober -n notes
kubectl rollout status deployment/notes-vmalert -n monitoring
kubectl rollout status deployment/notes-grafana -n monitoring
