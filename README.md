# Olympiad Services

Сервисы математических игр. Назначение приложений и стек описаны в [спецификации](docs/specification.md).

## Локальный запуск

Скопируй [`.env.example`](.env.example) в `.env` в корне и заполни четыре пароля PostgreSQL. Compose читает `.env`, Git игнорирует его. Пароли со знаками `$` или `#` заключай в одинарные кавычки. Для существующего Docker-тома значения должны совпадать с паролями созданных ролей.

Из корня репозитория выполни команду с работающим Docker Compose.

```sh
docker compose up --build --wait
```

Compose поднимает три серверных приложения, React-кабинет и PostgreSQL. При первом запуске PostgreSQL создаёт для каждого серверного приложения отдельную базу и роль. Перед запуском HTTP серверные приложения применяют свои миграции Alembic.

| Сервис | Проверка готовности | OpenAPI |
|---|---|---|
| Доступ и роли | [порт 8001](http://127.0.0.1:8001/ready) | [Swagger UI](http://127.0.0.1:8001/docs) |
| Задачи и печать | [порт 8002](http://127.0.0.1:8002/ready) | [Swagger UI](http://127.0.0.1:8002/docs) |
| Приём бланков | [порт 8003](http://127.0.0.1:8003/ready) | [Swagger UI](http://127.0.0.1:8003/docs) |

`GET /ready` возвращает `200` и `{"status": "ready"}`, когда приложение может выполнить запрос к своей базе. Если база недоступна, ответ содержит `503` и `{"status": "not_ready"}`.

Команда `docker compose ps` показывает состояние контейнеров, а `docker compose down` останавливает их с сохранением данных. PostgreSQL доступен внутри сети Compose. Учётные данные для локального запуска хранятся в `.env`.

[Проверка сервиса доступа в Swagger](docs/backend/access/review.md)

## Демо доступа и ролей

Демо на React находится в [`frontend/`](frontend/) и запускается в основном Compose.
Если нужен только кабинет и сервис доступа, выполни из корня репозитория:

```sh
docker compose up -d --build --wait frontend
```

Если аккаунтов ещё нет, создай первого администратора командой
`docker compose exec access python -m olympiad_access.bootstrap --login first.admin`
и введи пароль. Открой [кабинет](http://127.0.0.1:5173/) и войди под администратором.
У входа, обзора и аккаунтов свои адреса — `/login`, `/overview` и `/accounts`.
Кабинет хранит сессию в `HttpOnly` cookie, поэтому после обновления страницы вход сохраняется.
Прямой запрос к закрытой странице аккаунтов возвращает тот же HTTP `404`, что и несуществующий адрес.
В разделе «Аккаунты» создай составителя и войди под ним в другом браузере или приватном окне.
Из кабинета администратора измени роль составителя на представителя и нажми «Обновить права»
в кабинете участника. Список операций обновится в текущей сессии.

[Управление ролями и правами](docs/backend/access/permissions.md)

[Сетевой режим с HTTPS и mTLS](docs/backend/access/network.md)

## Браузерные проверки кабинета

Для тестов используй отдельное тестовое окружение Compose. Запусти кабинет с сервисом доступа и создай тестового администратора. Из каталога `frontend/` запусти:

```powershell
npm ci
npx playwright install chromium
$env:CABINET_TEST_ADMIN = 'test.admin'
$env:CABINET_TEST_PASSWORD = '<пароль тестового администратора>'
npm test
```

По умолчанию тесты подключаются к `http://127.0.0.1:5173`. Для другого адреса задай `CABINET_URL`. Они создают тестовый аккаунт со случайным логином и проверяют вход, смену роли, текущую сессию и HTTP-статус закрытой страницы.

## Проверки бэкенда

Для проверок установи `uv` и добавь OpenSSL 3 в PATH для теста mTLS. На Windows подходит OpenSSL из Git for Windows. Запусти из каталога `backend/`.

```sh
uv run --locked --all-packages --group codegen python generate_contracts.py
uv run --locked --all-packages pytest
uv run --locked --all-packages ruff check .
uv run --locked --all-packages ruff format --check .
uv run --locked --all-packages mypy .
```

Тесты `/ready` в `backend/tests/` направляют приложения на недоступный адрес и проверяют ответ `503`. GitHub Actions также запускает Compose в отдельном окружении со свежим томом PostgreSQL. Эта проверка запускает миграции и ждёт готовности всех трёх сервисов. Интеграционные тесты доступа используют отдельную базу по адресу ACCESS_TEST_DATABASE_URL. [Как запустить тестовую БД](docs/backend/access/review.md#интеграционные-тесты).

## Как устроен бэкенд

- `backend/services/` содержит три приложения. У каждого свой Python-пакет и каталог ревизий Alembic.
- `backend/runtime/` содержит общий код запуска FastAPI, настройки подключения к PostgreSQL и обработчик `/ready`.
- `backend/postgres/init.sql` создаёт базы и роли при инициализации пустого тома. Дальнейшие изменения схемы каждого сервиса выполняет Alembic.

В Compose один контейнер из образа `postgres:17-alpine`. Внутри него один сервер PostgreSQL обслуживает три отдельные базы: `access`, `tasks_print` и `submissions`. Каждый сервис получает `DATABASE_NAME`, `DATABASE_USER` и `DATABASE_PASSWORD` для подключения к своей базе.

## Материалы для проверки сервиса доступа

Предлагаемый формат сдачи при ограничении в 20 000 байт на файл кода или машинных данных — два архива из одного коммита. В первом остаются исходники, тесты, инструкции и документация. Вспомогательные инструменты дизайна доступны в репозитории. Второй архив содержит неизменённые версии зависимостей.

```sh
git archive -o ../access-source.zip HEAD -- . ':(exclude).agents/skills/design-system' ':(exclude).agents/skills/ui-ux-pro-max' ':(exclude)backend/uv.lock' ':(exclude)frontend/package-lock.json'
git archive -o ../access-locks.zip HEAD -- backend/uv.lock frontend/package-lock.json
```

Для запуска распакуй оба архива в один каталог с сохранением путей. В обычном клоне уже есть оба lock-файла.
