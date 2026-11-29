#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
REPO_ROOT="$(cd ../.. && pwd)"
# Предполагается работающий minikube и выбранный контекст minikube.
if [[ "$(kubectl config current-context)" != "minikube" ]]; then
  echo 'Сначала выберите контекст: kubectl config use-context minikube' >&2
  exit 1
fi
for version in v1 v2; do
  minikube image build -t "notes-gateway-backend:$version" --build-opt "build-arg=APP_VERSION=$version" "$REPO_ROOT/backend"
done
helm upgrade --install notes-eg oci://docker.io/envoyproxy/gateway-helm   --version v1.10.0 --namespace envoy-gateway-system --create-namespace --wait --timeout 5m
kubectl apply -f manifests/00-namespace.yaml
kubectl apply -f manifests/01-database.yaml
kubectl rollout status statefulset/postgres -n notes-gateway --timeout=180s
kubectl wait -n notes-gateway --for=condition=complete job/notes-migrate --timeout=180s
kubectl apply -f manifests/02-app-v1.yaml -f manifests/03-app-v2.yaml
kubectl rollout status deployment/notes-v1 -n notes-gateway --timeout=180s
kubectl rollout status deployment/notes-v2 -n notes-gateway --timeout=180s
kubectl apply -f manifests/04-gateway.yaml -f manifests/05-httproute.yaml
kubectl wait -n notes-gateway --for=condition=Programmed gateway/notes-gateway --timeout=180s
kubectl get gateway,httproute -n notes-gateway
