#!/usr/bin/env bash
# Суфлёр для скринкаста по метрикам: показывает команду, ждёт Enter и выполняет её.
# Запуск на сервере из корня проекта:  ./k8s/monitoring/demo.sh
# Enter — выполнить, s + Enter — пропустить.

cd "$(dirname "$0")/../.." || exit 1
trap ':' INT

BOLD=$'\e[1m'; CYAN=$'\e[36m'; GRAY=$'\e[90m'; RESET=$'\e[0m'
step() {
  echo
  echo "${GRAY}# $1${RESET}"
  printf '%s$ %s%s' "$BOLD$CYAN" "$2" "$RESET"
  read -r answer
  [ "$answer" = "s" ] && return
  eval "$2"
}
# Красивый вывод ответа /api/v1/query: метрика {метки} = значение
export PRETTY='import json,sys
for r in json.load(sys.stdin)["data"]["result"]:
    m = r["metric"]; name = m.pop("__name__", "")
    keep = {k: v for k, v in m.items() if k in ("job", "pod", "operation", "handler", "status", "datname")}
    value = r["value"][1]
    print(f"{name}{keep} = {value}")'

# vmq 'PromQL' — запрос к VictoriaMetrics с коротким выводом
vmq() { echo "▸ $1"; curl -s http://localhost:8428/api/v1/query --data-urlencode "query=$1" | python3 -c "$PRETTY"; }

cleanup() { kill $(jobs -p) 2>/dev/null; }
trap cleanup EXIT

clear
step "VictoriaMetrics установлена Helm-чартом"         "helm list -n monitoring"
step "Поды VictoriaMetrics"                           "kubectl get pods -n monitoring"
step "Сервисы VictoriaMetrics"                        "kubectl get svc -n monitoring"
step "Приложение: postgres-0 — 2 контейнера (БД + postgres-exporter)" "kubectl get pods -n notes"
step "Аннотации service discovery у бэкенда"          "kubectl get deploy backend -n notes -o jsonpath='{.spec.template.metadata.annotations}' | python3 -m json.tool"
step "Проброс порта к VictoriaMetrics (в фоне)"       "kubectl port-forward svc/vm-single-victoria-metrics-single-server -n monitoring 8428:8428 >/dev/null 2>&1 & sleep 3"
step "Цели, найденные service discovery"              "curl -s http://localhost:8428/api/v1/targets | python3 -c 'import json,sys; [print(t[\"health\"], t[\"labels\"][\"job\"], t[\"scrapeUrl\"]) for t in json.load(sys.stdin)[\"data\"][\"activeTargets\"]]'"
step "Статус сбора: up по каждой цели"                "curl -s http://localhost:8428/api/v1/query --data-urlencode 'query=up' | python3 -c \"\$PRETTY\""
step "Какие метрики собраны: бизнес, рантайм, PostgreSQL" "curl -s http://localhost:8428/api/v1/label/__name__/values | python3 -m json.tool | grep -E '\"(notes_|note_content|process_resident|process_cpu_seconds_total|python_gc_collections|http_requests_total|pg_up|pg_stat_database_xact)'"
step "Метрики рантайма: память процессов"             "curl -s http://localhost:8428/api/v1/query --data-urlencode 'query=process_resident_memory_bytes{job=\"kubernetes-pods\"}' | python3 -c \"\$PRETTY\""
step "Метрики PostgreSQL (postgres-exporter)"         "curl -s http://localhost:8428/api/v1/query --data-urlencode 'query=pg_up or pg_stat_database_numbackends{datname=\"notes\"}' | python3 -c \"\$PRETTY\""
step "Бизнес-метрики до действия"                     "vmq 'sum(notes_created_total)'; vmq 'max(notes_stored)'"
step "Создаём заметку через API приложения"           "curl -s -H 'Content-Type: application/json' http://\$(minikube ip):30080/api/notes -d '{\"title\":\"Демо метрик\",\"content\":\"скринкаст\"}'; echo"
step "Ждём опрос (15 с) и окно свежести VictoriaMetrics (30 с)" "sleep 45"
step "Бизнес-метрики после: оба значения выросли на 1" "vmq 'sum(notes_created_total)'; vmq 'max(notes_stored)'"
step "Все бизнес-метрики по репликам"                 "curl -s http://localhost:8428/api/v1/query --data-urlencode 'query={__name__=~\"notes_.*_total\"}' | python3 -c \"\$PRETTY\""
step "Метрики самого бэкенда напрямую (порт 9100, только внутри кластера)" "kubectl port-forward -n notes deploy/backend 9100:9100 >/dev/null 2>&1 & sleep 3; curl -s http://localhost:9100/metrics | grep -E '^(notes_|python_info|process_resident)'"
echo
echo "${GRAY}# Готово — можно останавливать запись${RESET}"
