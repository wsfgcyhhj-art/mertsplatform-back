# Технический отчёт по реверс-инжинирингу `https://online.geeks.kg/`

**Дата аудита:** 2026-12-08  
**Целевой объект:** `https://online.geeks.kg/` (Geeks-Online, учётная запись ученика, read-only обход)  
**Цель:** инвентаризация UI-структуры, маршрутов, XHR/Fetch API-контрактов, сущностей, статусов и формул начисления (баллы / GeekCoins / скидки / QR) для последующего переноса в **MertsPlatform** (`~/MertsPlatform` и `~/MertsPlatform-frontend`).

---

## 1. Резюме аудита и артефакты

- **Охват:** пройдено 24 состояния страниц и вкладок (desktop `1440×900` и mobile `390×844`), перехвачено **42 уникальных XHR/Fetch эндпоинта** (с учётом пред-логина, дашборда и обхода), заблокировано мутирующих бизнес-запросов: **0** (строгий read-only режим, деструктивные кнопки не нажимались).
- **Дополнительно:** проанализирован основной клиентский бандл (`index-24d155e8.js`, 5.05 МБ) и ключевые ленивые чанки (`GeekShopPage`, `GeekShopHistory`, `GeekCoin`, `ListGeekCoins`, `ChatPage`, `AssistantPage`, `GradesTable`, `Rating`), что позволило восстановить полный список SPA-маршрутов (`RoutePath`) и клиентских констант.
- **Файлы артефактов:**
  - Сессия Playwright (права `600`, без паролей в логах): `/tmp/academy_auth_state.json`
  - Скриншоты (24 PNG): `/tmp/academy_audit/screenshots/`
  - Карта DOM и маршрутов: `/tmp/academy_audit/discovery.json`, `/tmp/academy_audit/ui_pages.json`
  - Агрегированный каталог API: `/tmp/academy_audit/api_catalog.json`

---

## 2. Карта разделов, UI-структуры, маршрутов и пользовательских сценариев

### 2.1. Глобальная навигация (Layout)
- **Левый Sidebar (Desktop) / Бургер-меню (Mobile `390×844`):**
  1. `/` — Главная
  2. `/chat` — Чаты
  3. `/assistant` — AI-Ассистент
  4. `/month` — Месяцы (учебные модули)
  5. `/schedule` — Расписание
  6. `/tabel` — Табель (посещаемость, оценки, контрольные, регламент скидок)
  7. `/homework` — Домашние задания
  8. `/workplan` — Учебный план
  9. `/profile` — Профиль (личный кабинет, оплата, документы, баланс GeekCoins)
  10. `/requests` — Менторство (запросы помощи)
  11. `/instructions` — Видеоинструкции
- **Верхняя панель (Header):**
  - Выпадающий селектор активной группы (например, `Geeks 70-2B31072026`).
  - Переключатель языка (`ru` / `ky` / `en`, `i18nextLng`).
  - Колокольчик уведомлений со счётчиком непрочитанных и выпадающей панелью.
  - Меню пользователя (аватар, имя, переход в профиль/магазин/историю GeekCoins).
- **Плавающая кнопка:** быстрый доступ к чату/поддержке справа внизу.

### 2.2. Полная карта SPA-маршрутов студента (из `RoutePath`)

| Маршрут | Раздел / Экран | Ключевые элементы и сценарии | Скриншот |
|---|---|---|---|
| `/` | Главная (Dashboard) | Таймер до ближайшего урока + кнопка «Перейти на стрим», карусель новостей, баннеры Инструкции и Geeks Shop, форма «Жалобы и предложения», визуальный Roadmap (1–6 мес. с % прогресса), переходы в Geeks Pro / GeekStudio, Реферальная программа, блоки «Как стать ментором/преподавателем» и «Наша команда» | `01_home_desktop.png`, `19_home_mobile.png` |
| `/month`, `/month/:id`, `/month/:id/:lessonId` | Месяцы и уроки | Список учебных модулей по месяцам с указанием преподавателя, дат и статуса оплаты (`is_payed`). Переход в конкретный месяц и урок | `02_month.png` |
| `/lesson/:lessonId`, `/lesson/:lessonId/quiz`, `/lesson/:lessonId/quiz/result` | Карточка урока и тест | Материалы урока, ссылки (Zoom), запись, видеоурок (`course_video`), привязанный тест (Quiz) и его результат | — |
| `/schedule`, `/schedule/:date` | Расписание | Календарь занятий группы с датой, временем, аудиторией (`room`, `floor`), форматом (`Оффлайн`/`Онлайн`), кнопкой «Общее расписание» | `03_schedule.png` |
| `/tabel` | Табель успеваемости | 4 таблицы на одном экране: **Посещение**, **Баллы за ДЗ** (включая `StandUp`), **Баллы за контрольные работы** (с комментариями), **Регламент скидок** | `04_tabel.png` |
| `/homework`, `/homework/:lessonId/` | Домашние задания | Список ДЗ по урокам с дедлайнами и статусами. Внутри ДЗ: таймер дедлайна, вкладки «Урок» (Видеоурок / Запись занятия), «Домашнее задание» (описание, файлы, ссылки, отправка, запрос помощи ментору), «ИИ-проверка» | `05_homework.png`, `05b_homework_detail.png` |
| `/workplan`, `/education_plan` | Учебный план | План тем по месяцам курса (`month`, `title`, `plan`) | `06_workplan.png`, `17_education_plan.png` |
| `/profile` | Профиль ученика | Аватар, лицевой счёт, направление и группа (read-only), редактируемые Telegram и телефон, виджеты оплаты (Mbank, BakaiBank, O!, VISA), скачивание документов (Welcome letter, Публичная оферта, PDF), баланс и монеты GeekCoins с предупреждением о сгорании | `07_profile.png`, `20_profile_mobile.png` |
| `/geekcoins` | Кошелёк / История GeekCoins | Сетка карточек полученных/отправленных GeekCoins (номиналы 150, 200, 250, дата, месяц, автор) | `08_geekcoins.png`, `22_geekcoins_mobile.png` |
| `/geekshop`, `/geekshop/history` | Geeks Shop и заказы | Отдельный компактный сайдбар. Каталог мерча и гаджетов с ценой в сомах и GeekCoin, баланс, пагинация, модалка товара, корзина и история заказов с отменёнными/подтверждёнными статусами | `09_geekshop.png`, `09b_geekshop_item_modal.png`, `10_geekshop_history.png`, `21_geekshop_mobile.png` |
| `/chat`, `/chat/:chatId` | Мессенджер | Список личных (с менторами/преподавателями) и групповых чатов, unread-счётчик, пины, вложения, упоминания, поиск по сообщениям, WebSocket | `11_chat.png`, `11b_chat_room.png` |
| `/assistant` | AI-Ассистент | Диалоговый интерфейс («Новый диалог», поиск по переписке), ответы с опорой на реальные данные студента (расписание, ДЗ, оценки, оплата) и указанием источников | `12_assistant.png` |
| `/requests`, `/requests/:helpId`, `/homework/:id/help_mentor` | Менторство | Запросы помощи по ДЗ к менторам и отслеживание статуса заявки | `13_requests.png` |
| `/notifications` | Уведомления | История уведомлений (`new_lesson_hw`, запуск стрима, поступление гиккоина) + Web Push (`push/public-key`) | `14_notifications.png` |
| `/instructions` | Инструкции | Список видеоинструкций и гайдов по курсу/платформе | `15_instructions.png` |
| `/pay_card` | Оплата обучения | Экран оплаты / реквизитов | `16_pay_card.png` |
| `/survey/:assignmentId`, `/lesson/:lessonId/survey/*` | Опросы (Monthly Quiz) | Ежемесячные опросы обратной связи по обучению | — |
| `/auth/binance/success`, `/auth-binance`, `/simulator/*` | Binance-модуль и Trading Simulator | Отдельный подмодуль для студентов Binance-курса (QR-код, новости, симулятор трейдинга, обучение) | `18_simulator.png` |

---

## 3. Каталог перехваченных XHR/Fetch API-запросов

> Все секреты, токены и PII (`email`, `phone`, `username`, `full_name`, `requisite`) отредактированы. Ниже сгруппированы 42 уникальных эндпоинта, зафиксированных в `api_catalog.json`, дополненных подтверждёнными маршрутами из клиентского бандла.

### 3.1. Auth, Профиль и Группы
| Метод | Путь | Query | Статус | Ключевые поля ответа |
|---|---|---|---|---|
| `POST` | `/api/v1/auth/signin/` | — | 200 / 400 | `data.{access_token, refresh_token, access_expire, refresh_expire, user{id, student_id, mentor_id, filial_id, balance, role, groups[], is_student, is_mentor, ...}, mentor{is_available, is_supreme}}` |
| `GET` | `/api/v1/auth/profile/` | — | 200 | `user{..., balance, document[{document, document_name, document_pdf}], groups[]}`, `default_group`, `filial`, `is_binance_student`, `please_make_payment`, `active_module`, `certificates[{certificate, certificate_name}]` |
| `GET` | `/api/v1/combined/default_groups/` | — | 200 | `results[{id, title, is_default}]` |
| `GET` | `/api/v1/mentor/profile/` | — | 200 | `user{id, student_id, rating, balance, is_supreme, is_techmentor, is_available, courses[]}` |

### 3.2. Учебный процесс, Уроки, Расписание, Roadmap
| Метод | Путь | Query | Статус | Ключевые поля ответа |
|---|---|---|---|---|
| `GET` | `/api/v1/combined/modules/` | `limit` | 200 | `results[{id, title, number, groups{id, title, course}, status, start_date, end_date, is_payed, teacher_id}]` |
| `GET` | `/api/v1/combined/lesson-s-homework/` | `limit` | 200 | `results[{id, title, month, topic, deadline, status, dynamic_status, help_request_status, help_request_mentor, lesson_id}]` |
| `GET` | `/api/v1/combined/lesson/{uuid}/` | — | 200 | `id, title, number, topic, module{..., can_send_homework}, links[{link_type, link}], files[], ls_homeworks{deadline, hw_description, is_sent, files, links}, recorded_links[], course_video{title, video_source, youtube_url}, has_quiz, quiz_attempted, status, dynamic_status` |
| `GET` | `/api/v1/combined/schedule/` | `group` | 200 | `data.{course{from, to}, lessons[{id, title, date, time, classroom{room, floor}, is_pasted, lesson_type, lesson_desc}]}` |
| `GET` | `/api/v1/students/next_lesson/` | — | 200 | `{date, id}` (используется для таймера на главной) |
| `GET` | `/api/v1/students/current-stream/` | — | 200 | `{count, lesson, stream, results[]}` |
| `GET` | `/api/v1/students/roadmap/{uuid}/group/{uuid}/` | — | 200 | `{progress_distribution[{month, status, percentage, completed_lessons}], lesson_per_week, months_count, current_month}` |
| `GET` | `/api/v1/students/education_plan/` | — | 200 | `results[{id, month, title, plan}]` |
| `GET` | `/api/v1/students/quizzes/pending/` | — | 200 | Массив ожидающих прохождения опросов/квизов |

### 3.3. Табель, Контрольные и Регламент скидок
| Метод | Путь | Query | Статус | Ключевые поля ответа |
|---|---|---|---|---|
| `GET` | `/api/v1/combined/tables/attandance-table/` | — | 200 | `{ordering[], "Месяц №1": [...], ..., "Месяц №6": [...]}` |
| `GET` | `/api/v1/combined/tables/grade-table/` | — | 200 | `[{ordering[], "Месяц №1": [number], ...}]` |
| `GET` | `/api/v1/combined/tables/test-table/` | — | 200 | `{"Месяц №N": {"Контрольная работа №1", "Комментарий 1", "Контрольная работа №2", "Комментарий 2", "Общий балл"}}` |
| `GET` | `/api/v1/combined/tests/` | — | 200 | Список контрольных тестов (`count, results[]`) |
| `GET` | `/api/v1/curator/students/{uuid}/month_results/` | — | 200 | Итоги месяца студента |
| `GET` | `/api/v1/students/discount_regulation/` | — | 200 | `[{id, amount, max_hw_point, min_hw_point, max_test_point, min_test_point, min_attandance_count}]` |

### 3.4. GeekCoins, Geeks Shop и Менторство
| Метод | Путь | Query | Статус | Ключевые поля ответа |
|---|---|---|---|---|
| `GET` | `/api/geekcoin/v1/student/geekcoin/month/{uuid}` | — | 200 | `[{id, student_id, month_id, transaction, amount, created_at, is_deleted, is_spent}]` |
| `GET` | `/api/geekcoin/v1/mentor/geekcoin` | `status`, `limit` | 200 | `[{id, help_request_id, ls_homework_id, mentor_id, geekcoin_id, geekcoin{amount, is_spent}, status, group_name, month_number, lesson_number, cancel_description, withdrawal_id}]` |
| `GET` | `/api/v1/geeks-shop/products/list/` | `offset`, `limit` | 200 | `results[{id, title, description, price_head, price_gc, image, quantity, is_deleted}]` |
| `GET` | `/api/v1/geeks-shop/order/items/` | — | 200 | Текущая корзина: `{id, status, balance, total_price_head, total_price_gc, items[]}` |
| `GET` | `/api/v1/geeks-shop/order/` | `offset`, `limit`, `q` | 200 | История заказов: `results[{id, status, total_price_head, total_price_gc, order_date, items[{id, title, price_head, price_gc, quantity, confirm_quantity}]}]` |
| `GET` | `/api/v1/mentor/help/help_requests/` | `limit`, `status` | 200 | Запросы помощи ментору |

### 3.5. Чаты, AI-Ассистент, Уведомления, Главная, QR (бандл)
| Метод | Путь | Query | Статус | Ключевые поля ответа |
|---|---|---|---|---|
| `GET` | `/api/chats/v1` | `limit`, `offset` | 200 | `data[{id, name, is_group, participants[], peer, unread_count, last_message, read_only, is_muted}]` |
| `GET` | `/api/chats/v1/{uuid}` | — | 200 | Метаданные конкретного чата и участники |
| `GET` | `/api/chats/v1/unread-total` | — | 200 | `{messages, chats}` |
| `GET` | `/api/messages/v1` | `chat_id` | 200 | `data[{id, content, sender, chat_id, status, is_edited, is_pinned, replied_message, attachments, mentions}], last_read_message_id` |
| `GET` | `/api/messages/v1/pinned` | `chat_id` | 200 | Закреплённые сообщения |
| `GET` | `/api/assistant/v1/health` | — | 200 | `{status, llm_configured, student_llm_configured}` |
| `GET` | `/api/assistant/v1/conversations` | `limit`, `offset` | 200 | `items[{id, role, created_at, preview, last_message_at}]` |
| `GET` | `/api/notification/v1/notification/history` | — | 200 | `[{id, subject, body, add_data{status, group_id, lesson_id, lesson_hw_id}, is_read, created_at}]` |
| `GET` | `/api/notification/v1/push/public-key` | — | 200 | `{public_key, enabled}` |
| `GET` | `/api/v1/main/news/` | — | 200 | Локализованные новости (`title_ru/ky`, `description_ru/ky`, `image_ru/ky`, `view_count`) |
| `GET` | `/api/v1/main/referral/` | — | 200 | `{id, description, image, steps[{id, description}]}` |
| `GET` | `/api/v1/main/suggestions/` | — | 200 | `{url}` (ссылка/форма жалоб и предложений) |
| `GET` | `/api/v1/main/teams/` | — | 200 | `[{id, full_name, position, image}]` |
| `GET` | `/api/v1/main/instructions/` | `offset`, `limit` | 200 | `results[{id, url, name, description}]` |
| `GET` | `/api/v1/binance/qr-code/` *(из бандла)* | — | — | QR-код Binance-студента (код ошибки отсутствия QR: `G124`) |

---

## 4. Модель данных: сущности, статусы и формулы начисления

### 4.1. Ключевые сущности и поля
- **Student / User:** `id`, `student_id`, `mentor_id`, `filial_id`, `balance` (строка с 2 знаками), `role`, `groups[]`, `default_group`, `document[]` (`document_pdf`), `certificates[]`, `is_binance_student`, `please_make_payment`.
- **Module (Месяц):** `id`, `title` (`Месяц №N`), `number`, `status` (`past`, ...), `start_date`, `end_date`, `is_payed`, `can_send_homework`.
- **Lesson & Homework (`ls_homeworks`):** `id`, `number`, `topic`, `deadline`, `hw_description`, `links[]` (`Zoom`), `recorded_links[]`, `course_video` (`youtube_url`, `video_source`), `has_quiz`, `quiz_attempted`, `status` / `dynamic_status` (например, `"Новое домашнее задание"`), `help_request_status`.
- **GeekCoin:** `id`, `student_id`, `month_id`, `amount` (наблюдаемые номиналы в UI: `150`, `200`, `250`, `300`), `is_spent`, `is_deleted`, `transaction`. Переводы менторам: `mentor_geekcoin` (`status: "Отправлен"`, `ls_homework_id` или `help_request_id`, `cancel_description`, `withdrawal_id`).
- **ShopProduct / ShopOrder:** `price_head` (цена в сомах), `price_gc` (цена в GeekCoins), `quantity`, `confirm_quantity`, `status` (например, `"Заказ отменен"`).

### 4.2. Подтверждённые формулы и бизнес-правила
1. **Курс GeekCoin ↔ Сом (подтверждено в UI `09_geekshop.png` и API):**
   $$\text{price\_gc} = \text{round}\left(\frac{\text{price\_head}}{1.1},\ 2\right)$$
   Примеры с экрана: `2000.00 сом → 1818.18 GC`, `1000.00 сом → 909.09 GC`, `150.00 сом → 136.36 GC`.
2. **Сгорание GeekCoins (подтверждено в UI `07_profile.png`):**
   - Неиспользованные GeekCoins **сгорают при переходе на следующий месяц** (`«Неиспользованные GeekCoins исчезнут при переходе на следующий месяц»`).
   - Месячные монеты привязаны к `month_id` (`/api/geekcoin/v1/student/geekcoin/month/{uuid}`).
3. **Регламент скидок за успеваемость (подтверждено API `/discount_regulation/` и UI `04_tabel.png`):**
   - 8 уроков в месяце, до 10 баллов за ДЗ (максимум **80** за ДЗ), до 100 баллов за 2 контрольные работы (`Контрольная №1 + Контрольная №2 = Общий балл`), учёт посещаемости (`1` оффлайн, `онлайн`, `0` пропуск) + колонка `StandUp`.
   - Пороги скидки (сом):
     - **5000 сом:** ДЗ `76–80`, Контрольные `95–100`, Посещений `≥ 8`
     - **4000 сом:** ДЗ `71–75`, Контрольные `80–100`, Посещений `≥ 6`
     - **3000 сом:** ДЗ `65–70`, Контрольные `80–100`, Посещений `≥ 6`
     - **2500 сом:** ДЗ `65–80`, Контрольные `50–79`, Посещений `≥ 6`
     - **2000 сом:** ДЗ `55–64`, Контрольные `80–100`, Посещений `≥ 6`
     - **1000 сом:** ДЗ `55–64`, Контрольные `50–79`, Посещений `≥ 6`
4. **Реферальная программа (подтверждено UI `01_home_desktop.png`):**
   - При записи друга по реферальной ссылке: друг получает скидку, пригласивший получает **1000 гиккоинов** (или скидку 1000 гиккоинов).
5. **QR-механика (обнаружено в JS-бандле `index-24d155e8.js`):**
   - Эндпоинт `/api/v1/binance/qr-code/` с кодом ошибки `G124` при отсутствии QR (`NO_QR_CODE`). Точная серверная логика генерации/валидации QR скрыта на бэкенде.

---

## 5. Gap-анализ и дорожная карта переноса в MertsPlatform

Сопоставлено с `~/MertsPlatform/django_admin/admin_panel/models.py`, `config/urls.py` и `~/MertsPlatform-frontend/src/components/router.jsx`.

| Функция `online.geeks.kg` | Статус в MertsPlatform | Что уже есть в MertsPlatform | Что нужно добавить (Backend + Frontend) |
|---|---|---|---|
| **Магазин и заказы** | **Есть** | `ShopProduct`, `ShopOrder`, баланс монет, `/shop` | По желанию: двойная цена (сом + монеты по курсу `1.1`), корзина как сущность до оформления |
| **Roadmap по месяцам** | **Есть** | `RoadmapView`, `SkillStatusOverride`, `/roadmap` | Визуальный прогресс-трекер по месяцам с `%` на главной странице |
| **Задания и AI-ревью** | **Есть** | `Task`, `Submission`, GitHub preflight, AI-ревью в Telegram | Таймер дедлайна, вкладка **«ИИ-проверка»** (диалоговый тест понимания темы урока) |
| **AI-наставник** | **Частично** | `TutorAskView` (только внутри конкретного урока, 20 вопр./день) | **Сквозной AI-ассистент (`/assistant`)** с историей диалогов, поиском и контекстом расписания/ДЗ/оценок/оплаты + цитирование источника |
| **Табель и Регламент скидок** | **Нет** | Есть только `LeaderboardView` и `ScoreAdjustment` | **P1:** Таблицы посещаемости (`оффлайн/онлайн/0`), матрица ДЗ + StandUp, контрольные работы, модель `DiscountRegulation` и расчёт скидки |
| **Кошелёк монет (месячный цикл + менторство)** | **Частично** | Баланс монет в `ShopBalanceView` без сгорания и P2P | **P1:** Политика сгорания/срока действия монет по месяцам (опционально), карточки номиналов, **отправка монет ментору за помощь** |
| **Запросы помощи ментору (`/requests`)** | **Нет** | Нет | **P1:** Модель `HelpRequest`, привязка к заданию/уроку, статусы заявки, выбор ментора |
| **Расписание и Стримы** | **Нет** | В уроках есть только порядок и месяц | **P1:** Даты/время занятий, аудитория/этаж, формат (Оффлайн/Онлайн), таймер до ближайшего урока + ссылка на стрим |
| **Встроенные чаты и Web Push** | **Нет** | Уведомления только через Telegram-бота | **P2:** Групповой и личные чаты (REST + WS), unread-счётчик, колокольчик в header + Web Push |
| **Тесты (Quizzes) и Ежемесячные опросы** | **Нет** | Нет | **P2:** Онлайн-тестирование по уроку (`Quiz`) и ежемесячные опросы обратной связи (`Survey`) |
| **Документы, Сертификаты, Оплата обучения** | **Частично** | В профиле нет платёжных виджетов и выдачи договоров | **P2:** Хранение/выдача PDF-документов (`document_pdf`), сертификатов, интеграция оплаты или реквизитов |
| **QR-коды (посещаемость / пропуск)** | **Нет** | Нет | **P2:** Генерация/сканирование QR для отметки посещаемости или спец-модуля |
| **Рефералка, Жалобы и предложения, Видеоинструкции** | **Частично** | Была PDF-инструкция (`InstructionPdfView`) | **P3:** Секция видеоинструкций, форма обратной связи руководству, реферальный трекер |

### Приоритетный план переноса
- **P1 (Ядро учебного процесса и мотивации):**
  1. **Табель (`/tabel`)** с посещаемостью, ДЗ, StandUp, контрольными и автоматическим расчётом скидок.
  2. **Расписание (`/schedule`)** + таймер ближайшего урока на главной.
  3. **Запросы помощи менторам (`/requests`)** с вознаграждением монетами и **карточка урока с вкладкой «ИИ-проверка»**.
- **P2 (Коммуникации и сервисы):**
  4. **Глобальный AI-ассистент (`/assistant`)** поверх существующего клиента AI-ревью (с историей диалогов и контекстом профиля/ДЗ/расписания).
  5. **In-App уведомления (колокольчик) + групповой чат** (или глубокая связка с Telegram).
  6. **Онлайн-квизы по урокам**, **документы/сертификаты** и **QR-посещаемость**.
- **P3 (Контент и рост):**
  7. Реферальная программа, страница видеоинструкций, блок «Жалобы и предложения».

---

## 6. Операционная заметка по безопасности

- Сессия сохранена в `/tmp/academy_auth_state.json` с правами `600` (`-rw-------`). Токены, пароли и личные данные аккаунта **не включены** в данный отчёт.
- После завершения всех работ по изучению сессии рекомендуется удалить `/tmp/academy_auth_state.json` и `/tmp/academy_audit/session_storage.json` (`rm -f /tmp/academy_auth_state.json /tmp/academy_audit/session_storage.json`).
