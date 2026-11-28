# Notes

Простой сервис заметок: создать, посмотреть, изменить, удалить заметку.
Описание и соответствие 12 факторам — в [Отчёт.md](Отчёт.md).

## Запуск

```bash
cp .env.example .env
docker compose up --build
```

Откройте http://localhost:8080.

## Запуск в Kubernetes (minikube)

Манифесты лежат в [k8s/](k8s/), отчёт — [k8s/Отчёт.md](k8s/Отчёт.md), сценарий демонстрации — [k8s/DEMO.md](k8s/DEMO.md).

```bash
minikube start --driver=docker --container-runtime=docker
eval $(minikube docker-env)
docker build -t notes-backend:1.0.0 ./backend
docker build -t notes-frontend:1.0.0 ./frontend
kubectl apply -f k8s/
minikube service frontend -n notes --url
```

## Метрики: VictoriaMetrics

Бэкенд отдаёт метрики (рантайм, FastAPI, бизнес-метрики) на `:9100/metrics`, PostgreSQL — через сайдкар
`postgres-exporter` на `:9187`. VictoriaMetrics находит поды по аннотациям `prometheus.io/*`.
Values Helm-чарта — [k8s/monitoring/](k8s/monitoring/), отчёт — [k8s/monitoring/Отчёт.md](k8s/monitoring/Отчёт.md).

```bash
helm repo add vm https://victoriametrics.github.io/helm-charts/ && helm repo update
helm install vm-single vm/victoria-metrics-single -n monitoring --create-namespace -f k8s/monitoring/vm-single-values.yaml
kubectl port-forward svc/vm-single-victoria-metrics-single-server -n monitoring 8428:8428
curl "http://localhost:8428/api/v1/query?query=up"
```

## Логи: Victoria Logs + Vector

Приложение пишет логи в JSON в stdout; DaemonSet Vector собирает их со всех подов и отправляет в Victoria Logs.
Манифесты — [k8s/logging/](k8s/logging/), отчёт с запросами LogsQL — [k8s/logging/Отчёт.md](k8s/logging/Отчёт.md).

```bash
kubectl apply -f k8s/logging/
kubectl port-forward -n logging svc/victoria-logs 9428:9428   # UI: http://localhost:9428/select/vmui/
```

## Структура

```
backend/
  main.py          весь бэкенд: REST API на FastAPI
  schema.sql       схема БД
  migrate.py       разовый процесс, создаёт схему
frontend/
  public/index.html, style.css, app.js   страница, стили, логика
  nginx/default.conf.template     nginx: статика + прокси /api на бэкенд
docker-compose.yml                db → migrate → backend → frontend
```

## 12 факторов

Подробная аргументация — в [Отчёт.md](Отчёт.md). Коротко:

| # | Фактор | Как выполнен | Где смотреть |
|---|---|---|---|
| I | Кодовая база | Один git-репозиторий, из него разворачиваются все окружения; различаются только переменные окружения | этот репозиторий |
| II | Зависимости | Явно перечислены с точными версиями и ставятся внутрь образа; системные пакеты не нужны (`psycopg[binary]`); базовые образы зафиксированы по версии | `backend/requirements.txt`, `*/Dockerfile` |
| III | Конфигурация | Всё, что меняется между окружениями, — в переменных окружения: `DATABASE_URL`, `PORT`, `BACKEND_URL`, `NGINX_PORT`. В коде нет паролей и адресов, `.env` не коммитится | `.env.example`, `backend/main.py`, `frontend/nginx/default.conf.template` |
| IV | Сторонние службы | PostgreSQL подключается по `DATABASE_URL`; чтобы перейти на другую БД (например, облачную), достаточно поменять переменную | `docker-compose.yml` |
| V | Сборка, релиз, выполнение | Сборка — `docker compose build` (образ), релиз — образ + `.env`, выполнение — `docker compose up`. Код в запущенном контейнере не меняется | `*/Dockerfile`, `docker-compose.yml` |
| VI | Процессы без состояния | Бэкенд ничего не хранит в памяти между запросами, все данные — в PostgreSQL. Черновик заметки живёт в `localStorage` браузера, а не на сервере | `backend/main.py` |
| VII | Привязка портов | Бэкенд сам поднимает HTTP-сервер (Uvicorn) на `$PORT`, nginx — на `$NGINX_PORT` | `backend/Dockerfile` |
| VIII | Параллелизм | Масштабирование запуском копий: `docker compose up --scale backend=3`; заголовок `X-Instance` показывает, какая копия ответила | `backend/main.py` |
| IX | Утилизируемость | Старт меньше секунды; по `SIGTERM` Uvicorn дожидается текущих запросов и завершается (`exec` в Dockerfile делает его PID 1); незавершённые транзакции откатывает PostgreSQL | `backend/Dockerfile` |
| X | Паритет окружений | В разработке те же образы, тот же `docker-compose.yml` и тот же PostgreSQL 16, что и в эксплуатации | `docker-compose.yml` |
| XI | Журналирование | Логи пишутся в stdout/stderr (Uvicorn, nginx), файлов логов нет; собирает их окружение: `docker compose logs backend` | — |
| XII | Админ-процессы | Создание схемы БД — разовый процесс `python migrate.py` из того же образа с тем же `DATABASE_URL`; в compose это сервис `migrate`, он отрабатывает перед бэкендом. Повторный запуск безопасен (`CREATE TABLE IF NOT EXISTS`) | `backend/migrate.py`, `backend/schema.sql` |

## API

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/notes` | список заметок |
| GET | `/api/notes/{id}` | одна заметка |
| POST | `/api/notes` | создать: `{"title": "...", "content": "..."}` |
| PUT | `/api/notes/{id}` | изменить: `{"title": "...", "content": "..."}` |
| DELETE | `/api/notes/{id}` | удалить |
| GET | `/api/health` | проверка, что бэкенд и БД живы |

## SLI / SLO / SLA (домашнее задание №5)

Развёртывание в существующий minikube: `bash k8s/slo/deploy.sh`.
Пробер проверяет CRUD через frontend раз в 5 секунд. Метрики хранятся в VictoriaMetrics;
правила минутной доступности вычисляет vmalert; dashboard поставляется автоматически в Grafana.

```bash
kubectl port-forward -n monitoring svc/notes-grafana 3000:3000
# http://localhost:3000/d/notes-slo/
```

Отчёт и формулы: [k8s/slo/Отчёт.md](k8s/slo/Отчёт.md).

Для чтения формул откройте [queries.promql](k8s/slo/queries.promql): выражения разбиты на строки и снабжены пояснениями.
Рабочие минутные правила находятся в [20-rules.yaml](k8s/slo/20-rules.yaml), в блоке `rules.yaml`.
`queries.json` используется скриптом проверки; отдельные копии выражений в правилах и дашборде при изменении логики нужно обновлять согласованно.
Демонстрация: `bash k8s/slo/run-demo.sh` на сервере.

## Записи демонстраций

- [Сбор метрик в VictoriaMetrics](k8s/monitoring/screencast.mov).
- [SLI/SLO/SLA: деградация и восстановление](k8s/slo/notes-slo-demo.mp4).
