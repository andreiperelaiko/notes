#!/usr/bin/env bash
set -euo pipefail
service=$(kubectl get service -n envoy-gateway-system   -l gateway.envoyproxy.io/owning-gateway-namespace=notes-gateway,gateway.envoyproxy.io/owning-gateway-name=notes-gateway   -o jsonpath='{.items[0].metadata.name}')
[[ -n "$service" ]]
# Туннель именно к Envoy, а не к одному из backend Service.
exec kubectl port-forward -n envoy-gateway-system "service/$service" 18090:80 --address=127.0.0.1
