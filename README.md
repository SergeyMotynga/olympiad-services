# Olympiad Services

Сервисы математических игр. Назначение приложений и стек описаны в [спецификации](docs/specification.md).

## Локальный запуск

Из корня репозитория выполни команду с работающим Docker Compose.

```sh
docker compose up --build --wait
```

Compose поднимает три приложения, PostgreSQL и отдельные экземпляры Redis для доступа и печати. До слияния [PR № 9](https://github.com/SergeyMotynga/olympiad-services/pull/9) Docker собирает Access из коммита `c4c2b84` на GitHub. Для первой сборки нужен доступ к репозиторию. При первом запуске PostgreSQL создаёт для каждого приложения отдельную базу и роль. Перед запуском HTTP каждое приложение применяет свои миграции Alembic. Python и зависимости устанавливаются внутри Docker-образов.

| Сервис | Проверка готовности | OpenAPI |
|---|---|---|
| Доступ и роли | [порт 8001](http://127.0.0.1:8001/ready) | [Swagger UI](http://127.0.0.1:8001/docs) |
| Задачи и печать | [порт 8002](http://127.0.0.1:8002/ready) | [Swagger UI](http://127.0.0.1:8002/docs) |
| Приём бланков | [порт 8003](http://127.0.0.1:8003/ready) | [Swagger UI](http://127.0.0.1:8003/docs) |

`GET /ready` возвращает `200` и `{"status": "ready"}`, когда приложение может выполнить запрос к своей базе. У печати дополнительно проверяется связь с Access. Для новых входов в Access есть отдельная проба `/ready/login` с проверкой Redis. Проба `/live` не обращается к зависимостям. Если база недоступна, ответ содержит `503` и `{"status": "not_ready"}`.

Команда `docker compose ps` показывает состояние контейнеров, а `docker compose down` останавливает их с сохранением данных. PostgreSQL доступен внутри сети Compose. Учётные данные в конфигурации используются для локального запуска.

## Каталог и печать

[Повторная проверка, сценарии и замеры](docs/backend/tasks-print/review.md)

Создай первого администратора командой `docker compose exec access python -m olympiad_access.bootstrap --login demo.admin`. Введи пароль по приглашению. Для входа используй [интерфейс задач](frontend/tasks-print/README.md) или `POST /auth/login` на порту 8001. Для API на порту 8002 передай полученный токен в `Authorization: Bearer …`.

При запуске сервис регистрирует операции по gRPC на `access:50051`. Общий токен регистрации `TASKS_REGISTRATION_TOKEN` предназначен для локального стенда. Администратор получает все операции. Права составителя `tasks:list`, `tasks:create` и `tasks:update` можно назначить через `PATCH /roles/{role_id}/permissions` в Swagger сервиса доступа.

На **отдельном свежем стенде** вместо ручного создания администратора запусти `python scripts/check_tasks_access.py` из корня проекта. Скрипт создаёт тестовые аккаунты, проверяет каталог, выдачу PDF и отзыв доступа, затем временно приостанавливает контейнер Access. После его возобновления скрипт проверяет, что при отказах задачи и комплекты не появились. GitHub Actions выполняет эту проверку в задании «Запуск сервисов».

## Проверки бэкенда

Если локально уже установлен `uv`, запусти из каталога `backend/`.

```sh
uv run --locked --all-packages --group codegen python generate_contracts.py
uv run --locked --all-packages pytest
uv run --locked --all-packages ruff check .
uv run --locked --all-packages ruff format --check .
uv run --locked --all-packages mypy .
```

Тесты `/ready` в `backend/tests/` направляют приложения на недоступный адрес и проверяют ответ `503`. GitHub Actions также запускает Compose в отдельном окружении со свежим томом PostgreSQL. Эта проверка запускает миграции и ждёт готовности всех трёх сервисов.

## Как устроен бэкенд

- `backend/services/` содержит три приложения. У каждого свой Python-пакет и каталог ревизий Alembic.
- `backend/runtime/` содержит общий код запуска FastAPI, настройки подключения к PostgreSQL и обработчик `/ready`.
- `backend/postgres/init.sql` создаёт базы и роли при инициализации пустого тома. Дальнейшие изменения схемы каждого сервиса выполняет Alembic.

В Compose один контейнер из образа `postgres:17-alpine`. Внутри него один сервер PostgreSQL обслуживает три отдельные базы: `access`, `tasks_print` и `submissions`. Каждый сервис подключается со своей ролью и указывает имя своей базы в `DATABASE_URL`.
