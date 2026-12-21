# Как проверить сервис доступа

## Вход и создание аккаунтов

1. Заполни `.env` по [инструкции запуска](../../../README.md#локальный-запуск). Затем из корня запусти `docker compose up --build --wait`.
2. Создай первого администратора. Скрипт попросит пароль в терминале.

   ```sh
   docker compose exec access python -m olympiad_access.bootstrap --login first.admin
   ```

3. Открой [Swagger](http://127.0.0.1:8001/docs). В `POST /auth/login` введи логин и пароль администратора. Скопируй `access_token` из ответа и вставь его в **Authorize**.
4. Выполни `GET /roles` и возьми `id` нужной роли, например `author`. Выполни `POST /accounts` с логином `demo.author`, паролем и числовым `role_id`. В ответе будут ID аккаунта, нормализованный логин и `role_id`. Для смены роли передай новый `role_id` в `PATCH /accounts/{account_id}/role`.
5. Войди дважды под созданным аккаунтом. Авторизуй первый токен и выполни `POST /auth/logout`. Первый токен становится недействительным. Второй можно использовать для отдельного выхода.

## Проверка доступа между сервисами

Контракт `CheckAccess` находится в [access.proto](../../../backend/contracts/src/olympiad_contracts/access.proto). В сети Docker Compose адрес сервиса — `access:50051`. Сервис принимает токен и код операции. При разрешении результат включает UUID аккаунта. При отказе поле идентификатора пустое.

| Роль | Операции |
|---|---|
| Администратор | Все перечисленные gRPC-операции, включая `tasks:print` и `submissions:open`. Через HTTP API создаёт аккаунты и назначает роли. |
| Составитель заданий | `tasks:list`, `tasks:create`, `tasks:update`. |
| Представитель | `submissions:list`, `submissions:create`, `submissions:update`. |
| Проверяющий | Может войти в систему. Операции проверки ответов появятся на этапе реализации проверки. |

## Интеграционные тесты

Тестовый PostgreSQL поднимается отдельно и слушает только на локальном порту `55432`. Тесты применяют миграции к базе `access_test`.

```powershell
docker compose -f compose.access-test.yaml up -d --wait
$env:ACCESS_TEST_DATABASE_URL = 'postgresql+asyncpg://access_test_app:access_test@127.0.0.1:55432/access_test'
Set-Location backend
uv run --locked --all-packages --group codegen python generate_contracts.py
uv run --locked --all-packages pytest
```

Из корня репозитория `docker compose -f compose.access-test.yaml down` останавливает тестовую БД.

## Повторная проверка от 21 декабря

На отдельном стенде Compose с тестовым администратором test.admin задайте CABINET_TEST_PASSWORD и выполните `python3 scripts/check_login_readiness.py` из корня. Скрипт временно останавливает Redis. Эти же шаги есть в backend-ci.yaml.

| Запрос | До остановки | Без Redis | После запуска |
| --- | --- | --- | --- |
| GET /ready/login | 200 | 503 | 200 |
| POST /auth/login | 200 | 503 | 200 |
| GET /auth/me с прежним токеном | — | 200 | 200 |

Во время сбоя GET /live и GET /ready вернули 200. Первая проба проверяет процесс, вторая проверяет PostgreSQL для действующих сессий. Для новых входов используйте /ready/login, который дополнительно обращается к Redis.

Сессии храним сутки после истечения. Первая очистка через минуту после старта, затем каждый час. За транзакцию удаляется до 500 записей по индексу срока действия. После полной порции следующая запускается через секунду. Для ручной обработки одной порции внутри контейнера выполните `python -m olympiad_access.maintenance purge-sessions`.

После обновления всех экземпляров сервиса оператор явно выводит устаревшую операцию командой вида `python -m olympiad_access.maintenance retire-permission legacy legacy:read`. Команда сверяет владельца, снимает назначения и обновляет версии прав. Старая версия сервиса при повторной регистрации не сможет вернуть этот код. Для замены используйте новый код. Операции Access защищены от такого удаления.

Локально прошли 43 теста pytest, Ruff и mypy. В test_maintenance.py три запуска очистки удалили 500, 1 и 0 записей. Сохранились недавно истёкшая и действующая сессии. После вывода legacy:read и повторной регистрации операция осталась недоступной, право tasks:list сохранилось.
