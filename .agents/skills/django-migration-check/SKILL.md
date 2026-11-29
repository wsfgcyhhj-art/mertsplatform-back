---
name: django-migration-check
description: Аудит моделей, SQL и миграций Django в MertsPlatform для PostgreSQL 17. Применяй при изменении схемы, проверке managed = False и разборе индексов или блокировок.
---

# Аудит миграций MertsPlatform

1. Сверь `models.py`, `admin_panel/migrations/` и команды `install_base_schema`, `install_subscriptions`, `install_security`, `install_platform_updates`, `install_shop` из `django_admin/admin_panel/management/commands/`. Для `managed = False` проверяй SQL-инсталляторы и `db_table`/`db_column`. Миграции Django могут содержать состояние модели без создания физической таблицы. `PlatformSetting` управляется Django.
2. Проверь совместимость SQL с PostgreSQL 17 и со схемой после переноса из Neon. Через локальный PostgreSQL MCP в режиме `restricted` сверь фактические типы, nullability, значения по умолчанию, FK, уникальные ограничения и индексы в `pg_catalog`/`information_schema`. Для индексов сначала найди частые `WHERE`, `JOIN` и `ORDER BY` в Django. Получай план через `EXPLAIN` в MCP. Для фактических замеров используй `EXPLAIN (ANALYZE, BUFFERS)` для `SELECT` через `psql` локального контейнера `db` в транзакции `BEGIN READ ONLY` с `SET LOCAL statement_timeout = '15s'` и итоговым `ROLLBACK`. Режим `restricted` блокирует `EXPLAIN ANALYZE`.
3. Запрещай блокирующее DDL на больших таблицах в обычном релизе. Проверяй уровни блокировок, переписывание таблиц, длительность бэкфиллов и валидацию ограничений. Для большого индекса рассматривай `CREATE INDEX CONCURRENTLY` вне транзакции, для тяжёлых изменений — совместимые этапы с пакетным бэкфиллом. Сохраняй данные и совместимость приложения со старой схемой между этапами. При крупном изменении схемы следуй протоколу из `AGENTS.md`.
4. Запусти `manage.py check` и `makemigrations --check --dry-run`. Проверь прямой и повторный запуск bootstrap на отдельной тестовой PostgreSQL 17, если задача включает реализацию. Для аудита фиксируй расхождения с путём к модели/DDL, затронутые запросы и ожидаемую блокировку. Рабочую БД не изменяй, строки подключения в отчёт не включай.
