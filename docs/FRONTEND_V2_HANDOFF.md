# MertsPlatform V2 для Улара

Аудит 06.12.2026. [Vercel](https://mertsplatform.vercel.app/) отдавал бандл `assets/index-CP1I258Z.js`. Контракт — [OpenAPI](../django_admin/schema.yml), требования — [DESIGN.md](../DESIGN.md). Точные пути ниже относятся к этому опубликованному бандлу и API с префиксом `/api/v1`.

## Уже работает на Vercel

- **Вход и регистрация.** `/`, `/login` и `/register` приводят на `/auth`. Кнопка «Создать» переключает форму регистрации на `/auth`. Отправка форм на боевой API в аудит не входила.
- **Фоновое видео.** `GET /system/config` возвращает `platform.authBackgroundVideoUrl`, клиент ставит этот URL в `<video>`. Браузер получил `206 video/mp4` от `GET /media/auth-bg`.
- **Базовый автовход Telegram.** В локально перехваченном сценарии с `window.Telegram.WebApp.initData` клиент вызывает `ready()` и отправляет `POST /auth/telegram-webapp`. При `linked: true` и `accessToken` переходит на `/main`. При `linked: false` остаётся обычный экран входа. Реальная подписанная сессия Telegram не проверялась.
- **Страницы студента.** `/main`, `/lessons`, `/tasks`, `/achievements` и `/profile` отрисовались с локальными ответами API. Детали задачи показали `aiFeedback` из вложенной сдачи и отдельный комментарий ментора. В этом сценарии клиент вызвал `GET /tasks/{id}`.
- **Статическая инструкция.** Публичный файл Vercel `/MertsPlatform_Instruction.pdf` вернул `200 application/pdf`. Главная и меню продолжают ссылаться на него с конфигом текущей формы.

## Новое фоновое видео и WebP

Ролик `video_1.mp4` (локально предоставлен как `его.mp4`) заменяет встроенный `auth-background.mp4`: H.264, 1920×1080, 8 секунд, 2 858 578 байт. Источник — `GET /api/v1/media/auth-bg` или `platform.authBackgroundVideoUrl`.

На `/auth` и `/register` не накладывать `grayscale` или `opacity-30`: видео уже имеет тёмный графитовый фон и мягкий серебристый блик. Достаточно лёгкой виньетки по краям для читаемости формы:

```jsx
<video src={platform.authBackgroundVideoUrl} autoPlay loop muted playsInline className="fixed inset-0 -z-10 h-full w-full object-cover pointer-events-none" />
```

Новые изображения всех пяти типов сохраняются через Pillow с `lossless=True, quality=100, method=6`, EXIF-ориентацией и альфа-каналом. Ресайз — LANCZOS. Валидный WebP в пределах целевых размеров без требуемого EXIF-преобразования хранится исходными байтами, включая исходный lossy WebP. Старые изображения автоматически не перекодируются. Лимиты байтов относятся к загрузке, а не к результату lossless-кодирования.

## Осталось доделать на фронте

| Функция | Наблюдение и работа |
| --- | --- |
| Telegram Mini App | При `linked: false` показать привязку существующего аккаунта. `POST /api/v1/auth/telegram-webapp/link` принимает `{initData, login, password}`. Обработать истёкшую подпись, конфликт `409` и недоступность Telegram-сервиса. Проверить оба исхода в реальном Mini App. |
| GitHub и сдачи | В бандле отсутствует запрос preflight. Перед отправкой делать `POST /api/v1/submissions/validate-github` с Bearer и `{solutionLink}`, выводить `valid`, `fullName`, `lastCommitAt` или полевую ошибку `code` / `message`. Обрабатывать `429`, сохраняя ввод. Бандл отправляет на существующий `POST /api/v1/submissions`. Целевой V2-путь — `POST /api/v1/tasks/{id}/submissions` с `{solutionLink, comment?}`. |
| AI-ревью | Отрисовка `aiFeedback` уже есть. Принять асинхронное появление отзыва на тестовом аккаунте, дать обновить карточку через `GET /api/v1/tasks/{id}` или `GET /api/v1/submissions/{id}`. Выводить текст без небезопасного HTML. |
| Рейтинг и «Битва групп» | `/leaderboard` и `/leaderboard/groups` показывают клиентский экран 404, `/results` — «В процессе». Запросов к рейтингу в прогоне не было. Добавить `GET /api/v1/leaderboard` и `GET /api/v1/leaderboard/groups?month=2` или `?month=all`. Для групп доступны `rank`, `groupNumber`, `studentsCount`, `activeStudentsCount`, `averageScore`, `totalScore`, `acceptedTasksCount`. |
| Merts Shop и рамки | `/shop` показывает клиентский 404, запросов магазина нет. Подключить `GET /api/v1/shop/products`, `/api/v1/shop/balance` и `/api/v1/shop/orders/my`. Покупка — `POST /api/v1/shop/orders` с `{productId, expectedPriceCoins, requestId}`. При повторе использовать прежний UUID. Отобразить `PHYSICAL`, `STREAK_FREEZE`, `DEADLINE_EXTEND`, `AVATAR_FRAME`, цену, остаток и итоговый баланс. Купон — `POST /api/v1/tasks/{id}/apply-deadline-boost`, использовать `extendedUntil` и `deadlineBoosters`. Рамки — `unlockedAvatarFrames` из `GET /api/v1/users/me`, выбор через `PATCH /api/v1/users/me` с `{activeAvatarFrame}`. |
| PDF | В меню бандл ищет `instructionPdfUrl` в корне ответа, а главная использует статический путь. В обоих местах читать `platform.instructionPdfUrl` из `GET /api/v1/system/config`, резерв — `GET /api/v1/media/instruction` на API. Проверить обработку ошибки PDF и возврат в Telegram. |
| Виньетки | В опубликованном бандле нет чтения `authVignette`. В тесте с непустыми URL клиент их не запросил и оставил местные цитаты с авторами. Выбирать `platform.authVignette.login` или `.register` по режиму формы. Показывать `quote` без подписи автора. Загружать фото только при наличии `imageUrl`, при `null` или ошибке оставить цитату и резервное оформление. |

## VPS и контракт виньеток

SSH показал checkout `c0cfce7`. Во время сверки локальный и опубликованный `main` были на `51bdbb3`, разница состояла из коммита памяти. Все четыре сервиса `db`, `django_web`, `telegram_worker`, `telegram_bot` healthy. `GET /api/v1/health` и `GET /api/v1/system/config` вернули 200, БД `up`, бот `active`. VPS-проверка не инициировала деплой или перезапуск.

- `platform.authVignette` содержит `login` и `register` формы `{imageUrl: string | null, quote: string}`. В production обе настройки существуют, обе без ссылки на ассет и с дефолтной цитатой. Публичные `GET /api/v1/media/auth-vignette/login` и `/register` вернули `404`. После загрузки они вернут `200 image/webp` со стабильным URL и `Cache-Control: public, max-age=86400`.
- Загружать два фото через Unfold по пути `/admin/admin_panel/authvignette/` → «Виньетки (Вход / Регистрация)» → нужный экран. Раздел доступен владельцу. Поля «Фото» и «Цитата» редактируются отдельно по экрану. Фото принимается в JPEG/PNG/WebP до 10 МБ и 16 Мп, сервер вписывает его в 900×1200 без обрезки и увеличения.
- `AuthVignette` — proxy над `PlatformSetting` с ключами `auth_vignette_login` и `auth_vignette_register`. Приватный JSON хранит `asset_id` и `quote`, WebP хранится в PostgreSQL как `MediaAsset(AUTH_VIGNETTE)`. В проверенном `/app/media` файлов нет. Активное фоновое MP4 хранится отдельно в `MediaAsset(AUTH_BG_VIDEO)`, 3 924 739 байт. В `MediaAsset(DOCUMENT)` есть PDF на 28 255 байт, столько же отдал `GET /api/v1/media/instruction`.

## Мобильная приёмка 390×844

Playwright MCP, мобильный Chromium с touch. Публичный прогон использовал живые ответы и блокировал изменяющие запросы к VPS. Закрытые экраны и ветки Telegram проверены во втором прогоне с локальными ответами API, без производственного аккаунта.

| Экран | Наблюдение и исправление |
| --- | --- |
| `/auth`, режим регистрации | `body.scrollWidth=495` при корне 390. Вход/регистрация фиолетовые `rgba(168,85,247,.72)`. Вписать обе формы в доступную ширину, добавить связанные подписи полей, дать переключателю формы клавиатурную семантику кнопки и оставить место при открытой клавиатуре. |
| `/main` | `body.scrollWidth=1500`. Перестроить широкие секции в одну колонку с полями 16 px. Активная высота «Инструкция» в меню — 20 px, увеличить до 44 px. |
| `/lessons` | `body.scrollWidth=940`. Ограничить контейнер, iframe и навигацию доступной шириной. Консоль предупреждает `Unrecognized feature: 'web-share'`, пересмотреть `allow` у iframe. |
| `/tasks`, детали | `body.scrollWidth=390`. Фильтры и «Просмотр» имеют высоту 38 px. В деталях «Назад к заданиям» и «Просмотреть» — 33 и 31 px. Довести до 44 px, добавить подпись поиску и сохранить перенос длинных названий. |
| `/leaderboard`, `/leaderboard/groups`, `/shop`, `/results` | Клиентский 404 у первых трёх маршрутов, при этом документ Vercel отдаётся с 200. Заглушка `/results` имеет `body.scrollWidth=980`. Добавить рабочие маршруты, пункты меню, загрузку, пустой результат и повтор после ошибки. |
| `/achievements` | `body.scrollWidth=391`, активный фильтр `rgb(168,85,247)`. Убрать лишний пиксель и заменить акцент по токенам проекта. |
| `/profile` | `body.scrollWidth=1520`, мобильный layout viewport раздулся до 1511 px. Перестроить обложку, карточки и статистику в колонку. Кнопка Telegram фиолетовая. |

На проверенных экранах фон `#0b1220`. Применить Dark Zinc `#09090b`, поверхности `#18181b` и `#27272a`, основные действия Amber `#f59e0b` с тёмным текстом, видимый фокус и Emerald для успеха. Проверить отсутствие фиолетового и индиго во всех состояниях, зоны касания от 44×44 px и обе величины `documentElement.scrollWidth` / `body.scrollWidth` при 390 px. Видимых битых изображений в прогонах не найдено. Отдельно принять реальные аватары, виньетки, ошибки загрузки медиа, контраст и безопасные зоны в Telegram на iOS и Android.

### Запросы и консоль

- **Живые запросы браузера к VPS.** Все проверенные URL без сессии привели на `/auth`. `GET /api/v1/system/config` — 200 и `GET /api/v1/media/auth-bg` — 206. Для `/main`, `/lessons`, `/tasks`, `/achievements`, `/profile`, `/results` дополнительно `GET /api/v1/users/me` — 401. Аудит локально блокировал попытку `POST /api/v1/auth/refresh`. Связанные с ней `AxiosError: Network Error` и `ERR_FAILED` в консоли и `ERR_ABORTED` у части Range-запросов при навигации не являются ответами VPS. В живом браузерном прогоне HTTP 404/500 от VPS не было. Отдельные curl-проверки двух виньеток вернули 404.
- **С локальными ответами.** `GET /api/v1/system/config`, `/users/me`, `/lessons`, `/tasks`, `/tasks/audit-task`, `/achievements` и `POST /api/v1/auth/telegram-webapp` получили 200 от фикстур. На рейтинге и в магазине API-запросов не наблюдалось. Необработанных исключений JS в двух прогонах не было.
