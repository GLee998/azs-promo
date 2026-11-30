# Без кассиров — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** клиент регистрирует чек (имя, телефон, фото), сразу получает купон и сам гасит игрушку свайпом на глазах у кассира; касса и распознавание QR удаляются.

**Architecture:** FastAPI + SQLAlchemy (backend/app.py), статические сайты web/client и web/admin, Caddy. Новая колонка `registrations.name` (миграция 0003). Новый эндпоинт выдачи по токену заявки.

**Tech Stack:** Python 3 / FastAPI / Alembic / Postgres, ванильный JS.

**Spec:** docs/superpowers/specs/2026-11-30-no-cashier-design.md

## Global Constraints

- Игрушка — одна на номер телефона, проверка только по номеру (`souvenir_phone` уникален). Чеки не проверяются.
- Запас `SOUVENIRS` (1500) уменьшается при выдаче (свайпе), не при регистрации.
- Имя: обязательно, 2–60 символов после `strip()`; ошибка «Введите имя».
- Новые заявки сразу `status="issued"` с `Entry`; статус `waiting` не создаётся, авто-отмены нет.
- На прод — только после явного «да» пользователя; сначала тестовый стенд.

## Review Focus

1. Второй свайп той же заявки (двойной тап, перезагрузка) → 409, экран показывает «выдана», не ошибку.
2. Номер уже получил игрушку по другой заявке → новая заявка показывает «по этому номеру игрушка уже получена», свайпа нет.
3. Две заявки одного номера гасятся одновременно на двух телефонах → выдаётся одна (уникальный индекс).
4. Снятая с розыгрыша заявка → свайп недоступен (400).
5. Запас исчерпан между регистрацией и свайпом → 409 «Сувениры закончились», купон остаётся.

---

### Task 1: Бэкенд — имя, мгновенный купон, выдача по токену, удаление кассы

**Files:** Modify `backend/app.py`, `backend/test_app.py`, `backend/manage.py`; Create `backend/migrations/versions/0003_name_no_cashier.py`

**Interfaces (Produces):**
- `POST /api/registrations` form: `name, phone, consent, photo, station[, sms_code]` → `status_view`.
- `GET /api/registrations/status/{token}` → `status_view`.
- `POST /api/registrations/redeem/{token}` → `status_view`; 404 нет заявки; 400 не `issued`; 409 «Игрушка по этому номеру уже получена» / «Сувениры закончились».
- `status_view(db, r) -> dict`: `code, name, status, reason, entry, souvenir, toy, issued_at, issued_station`, где `toy ∈ {"due","given","given_other","sold_out",None}` (`None` — заявка не `issued`).
- `admin_view` добавляет `name`; `draw_view` winners добавляет `name`; реестр ищет по имени; фильтры `RegistryFilter = "" | "issued" | "souvenir" | "no_souvenir" | "disqualified"`; `registry_stats` → `total, issued, disqualified, souvenirs, souvenirs_total`.
- Удаляются: `/api/cashier/*`, `require_cashier`, `/api/admin/import/*`, `release_all_expired`/`release_expired`/`WAITING_TTL` логика; `eligible()` и розыгрыш без `only_checked` (всегда все `issued` без возврата; колонка `Draw.only_checked` пишется `False`).

- [ ] Тесты: переписать сценарии кассы под новый поток: `test_flow` (регистрация → issued + entry + toy=due → redeem → toy=given, issued_station = station; повторный redeem 409), `test_toy_once_per_phone` (вторая заявка номера: toy=given_other, redeem 409), `test_concurrent_redeem_single_toy`, `test_redeem_disqualified_400`, `test_souvenir_stock` (SOUVENIRS=1: второй номер → sold_out, redeem 409), `test_name_required` (пусто/1 символ → 400, 61+ обрезается нет — 400), поиск реестра по имени, имя у победителя. Удалить тесты кассы/импорта/истечения.
- [ ] Реализация в app.py по интерфейсам выше; миграция 0003: `name String(60) NULL`.
- [ ] `cd backend && ../.venv/bin/python -m pytest test_app.py -q` → всё зелёное.
- [ ] Commit.

### Task 2: Клиент — поле имени, экран свайпа, без QR

**Files:** Modify `web/client/index.html`, `form.js`, `i18n.js`, `fx.js`; Delete `web/shared/vendor/zxing-reader.js`, `zxing_reader.wasm`, `jsQR.js`, licenses для них; README vendor; `deploy/Caddyfile` CSP без `'wasm-unsafe-eval'`.

**Interfaces (Consumes):** Task 1 endpoints и `toy`.

- [ ] Форма: шаг 2 «Имя и телефон» (поле `#name`, ошибка `#nameErr`), без `qrStatus`/распознавания.
- [ ] Экран заявки: `toy=due` → блок с живыми часами (ЧЧ:ММ:СС) и слайдером «Проведите у кассы» (pointer-события, срабатывает >85 % ширины, кнопка-ползунок доступна с клавиатуры); после ответа — зелёный блок «Игрушка выдана · АЗС № N · ЧЧ:ММ» + конфетти; `given_other`, `sold_out`, снятая — свои строки. Номер купона и «Зарегистрировать ещё чек» как раньше. Удалить «Показать кассиру», ожидание и опрос.
- [ ] Кыргызские строки для всех новых текстов.
- [ ] Проверка в Chrome (Playwright) с локальным API: регистрация → свайп → «выдана»; перезагрузка показывает «выдана»; вторая заявка номера — «уже получена».
- [ ] Commit.

### Task 3: Админка, розыгрыш, удаление кассы из сборки и деплоя

**Files:** Modify `web/admin/index.html`, `admin.js`, `draw.html`, `draw.js`; Delete `web/kassa/`; Modify `build.sh`, `deploy/build-sites.sh`, `deploy/Caddyfile`, `deploy/docker-compose.yml`, `deploy/.env.example`, `deploy/README.md`, `README.md`, `render.yaml`.

- [ ] Реестр: имя в карточке и поиске, новые плитки/фильтры, без блока сверки CSV и галочек; текст «Как устроена проверка» под новую схему.
- [ ] Розыгрыш: без галочки «только сверенные», имя в таблице победителей.
- [ ] Касса удалена из сборки, Caddy, compose, документации.
- [ ] `bash deploy/tests/test_scripts.sh` и сборка `./build.sh client|admin` проходят.
- [ ] Commit.

### Task 4: Документы и выкладка

- [ ] Политика: имя в составе данных; убрать доступ кассира; статусы. Правила п. 5.3: игрушку выдаёт сотрудник АЗС после того, как участник отметит получение на экране. Показать тексты пользователю.
- [ ] Тестовый стенд: выложить, пройти сценарий в браузере на test-хосте.
- [ ] Прод — после «да» пользователя: pull (stash серверной правки Caddyfile), build-sites, `docker compose up -d --build`, restart caddy, миграция при старте API.
