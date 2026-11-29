# Notes

Сервис заметок: FastAPI, PostgreSQL и веб-интерфейс на JavaScript с nginx. Можно создавать, читать, изменять и удалять заметки.

В репозитории находятся исходники, конфигурация Docker Compose и Kubernetes, сбор логов и метрик, расчёты SLO и пример распределения трафика через Gateway API. Отчёты, скриншоты, видео и результаты измерений распространяются в архиве сдачи.

## Структура

```text
backend/               FastAPI, миграция БД, логи и метрики
frontend/              веб-интерфейс и nginx
prober/                автоматическая проверка CRUD
k8s/                   базовое развёртывание приложения
k8s/logging/           Vector и Victoria Logs
k8s/monitoring/        настройки VictoriaMetrics
k8s/slo/               пробер, vmalert, Grafana и формулы SLI/SLO
k8s/gateway/           две версии API Notes и маршрутизация 90/10
```

## Локальный запуск

Нужны Docker и Docker Compose. Команды выполняются из корня репозитория.

```bash
cp .env.example .env
docker compose up --build
```

Веб-интерфейс: http://localhost:8080. Порт можно изменить через `FRONTEND_PORT` в `.env`.

## Kubernetes: основное приложение

Нужны minikube с Docker-драйвером и kubectl.

```bash
minikube start --driver=docker --container-runtime=docker
kubectl config use-context minikube
minikube image build -t notes-backend:1.3.0 backend
minikube image build -t notes-frontend:1.1.0 frontend
kubectl apply -f k8s/00-namespace.yaml -f k8s/01-config.yaml -f k8s/02-postgres.yaml
kubectl rollout status statefulset/postgres -n notes --timeout=180s
kubectl apply -f k8s/03-migrate-job.yaml
kubectl wait -n notes --for=condition=complete job/migrate --timeout=180s
kubectl apply -f k8s/04-backend.yaml -f k8s/05-frontend.yaml
kubectl rollout status deployment/backend -n notes --timeout=180s
kubectl rollout status deployment/frontend -n notes --timeout=180s
minikube service frontend -n notes --url
```

В Kubernetes используются учебные настройки PostgreSQL из `k8s/01-config.yaml`.

## Gateway API: две версии, веса 90/10

Нужны работающий minikube, kubectl, Helm и Python 3. Для сборки образов и установки контроллера требуется интернет.

```bash
kubectl config use-context minikube
bash k8s/gateway/scripts/deploy.sh
```

Скрипт собирает общий код `backend/` в два образа: `notes-gateway-backend:v1` и `notes-gateway-backend:v2`. Версия задаётся аргументом сборки `APP_VERSION`. В `/api/version` версия v1 возвращает `Notes: stable release`, v2 — `Notes: canary release`; заголовок `X-App-Version` также содержит версию.

В namespace `notes-gateway` создаются отдельная БД, миграция, два Deployment и два ClusterIP Service. Envoy Gateway устанавливается Helm-чартом v1.10.0 в `envoy-gateway-system`. Gateway и HTTPRoute направляют запросы в `notes-v1` с весом 90 и в `notes-v2` с весом 10. Сервисы выбирают поды по меткам приложения и версии.

Чтобы открыть API через Gateway, в первом терминале выполните:

```bash
bash k8s/gateway/scripts/port-forward.sh
```

Во втором терминале:

```bash
curl -i http://127.0.0.1:18090/api/version
python3 k8s/gateway/scripts/test_distribution.py --count 200 --out k8s/gateway/results/repeat
```

Туннель ведёт к Envoy Proxy, который применяет HTTPRoute. Для minikube его сервис настроен как ClusterIP через EnvoyProxy: внешний LoadBalancer не нужен.

Измерительный прогон 29 ноября 2026 года дал **180 ответов v1 и 20 ответов v2**, все с HTTP 200. Веса задают относительные доли: при повторном запуске количество ответов может отличаться от 180/20. Каждый прогон сохраняйте в отдельный каталог. Скрипт создаёт CSV со всеми ответами и JSON со сводкой; эти результаты исключены из Git.

Все YAML находятся в [k8s/gateway/manifests/](k8s/gateway/manifests/). Версии сохраняют CRUD API и используют одну БД этого окружения. Пользовательские данные из основного namespace `notes` остаются отдельно.

## Логи, метрики и SLO

Бэкенд пишет JSON-логи в stdout. Vector собирает логи подов и передаёт их в Victoria Logs:

```bash
kubectl apply -f k8s/logging/
kubectl port-forward -n logging svc/victoria-logs 9428:9428
```

Интерфейс логов: http://localhost:9428/select/vmui/.

Метрики бэкенда доступны на порту 9100 по `/metrics`. В манифесте PostgreSQL предусмотрен сайдкар `postgres-exporter` на порту 9187. VictoriaMetrics собирает метрики по аннотациям подов; настройки находятся в `k8s/monitoring/vm-single-values.yaml`.

После развёртывания основного приложения SLO-компоненты устанавливаются командой:

```bash
bash k8s/slo/deploy.sh
kubectl port-forward -n monitoring svc/notes-grafana 3000:3000
```

Grafana: http://localhost:3000/d/notes-slo/. Пробер выполняет CRUD через frontend, vmalert запускает правила раз в минуту и сохраняет вычисленные показатели в VictoriaMetrics. В текущих правилах настроена запись показателей; уведомления об алертах не настроены.

- `k8s/slo/20-rules.yaml` — рабочие минутные формулы.
- `k8s/slo/queries.json` — запросы для разовой проверки `verify.py`.
- `k8s/slo/queries.promql` — читаемый справочник формул.
- `k8s/slo/dashboard.json` — определение панелей Grafana; копия включена в `30-grafana.yaml`.

При изменении формул обновляйте соответствующие копии согласованно. Скрипты демонстрации деградации находятся в `k8s/slo/`.

## API

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/notes` | Список заметок |
| GET | `/api/notes/{id}` | Одна заметка |
| POST | `/api/notes` | Создание: `{"title":"...","content":"..."}` |
| PUT | `/api/notes/{id}` | Изменение заметки |
| DELETE | `/api/notes/{id}` | Удаление заметки |
| GET | `/api/health` | Проверка бэкенда и соединения с БД |
| GET | `/api/version` | Версия и экземпляр приложения |
