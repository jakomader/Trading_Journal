# Торговый журнал — архитектура и план

Документ фиксирует решения этапа 0: структура репозитория, модель данных, API и этапы.
Эталон расчётов — книга `samples/Торговый_журнал_RUB_USD.xlsx`.

## Что взято из Excel

| Лист | Что воспроизводим |
|---|---|
| Журнал сделок | Вводимые поля B, D–H, K, N–S, Z, AA, AC; расчётные I–Y, AE–AP |
| Дашборд | Все метрики B12–B48 |
| Лимиты | Статус на дату контроля, «Решение», история нарушений |
| Цели | Недельная/годовая цель, факт vs цель |
| День / Неделя / Месяц / Квартал / Год | Таблицы по периодам со всеми столбцами |

Особенности формул, которые повторяем один в один:

* **Пик баланса** (AE) = максимум «депозита после сделки» по предыдущим сделкам — начальный депозит
  в пик не входит. Просадка = (баланс − пик) / пик.
* **Серии**: победа увеличивает серию побед, всё остальное (убыток, БУ) её обнуляет; аналогично для поражений.
* **Результат дня/недели/квартала** после сделки = накопленный P&L периода / баланс на начало периода.
* **«Сделка при превышенном лимите»**: накопленный P&L периода *до* сделки / баланс на начало периода ≤ −лимит.
* **Неделя** на листе «Неделя»: целевой баланс = начальный депозит × (1 + цель)ⁿ, n — номер недели от первой недели журнала.
* **Год**: баланс на начало = депозит до первой сделки года, цель = баланс на начало × (1 + цель года).
* Пустой курс USD → курс по умолчанию (84). В приложении: ручной курс → курс ЦБ на дату → курс по умолчанию.

## Счета, валюты, инструменты (решения от 03.10.2026)

* Несколько счетов/портфелей. У каждого — **своя базовая валюта** (RUB / USD / USDT), начальный депозит,
  лимиты, риск по оценкам и цели. Справочники (сетапы, теги, шаблоны заметок) общие.
* Валюта сделки: RUB / USD / USDT. Сумма пересчитывается в валюту счёта по курсу на дату сделки:
  USDT = USD 1:1, USD/RUB — ручной курс сделки → курс ЦБ на дату → курс по умолчанию из настроек.
* «Курс расчёта» сделки (fx_rate) = курс пересчёта валюты сделки в валюту счёта. calc.py работает в валюте счёта
  и о конкретных валютах не знает. Рублёвый счёт с USD-сделками = книга Excel.
* Портфель: текущие балансы всех счетов в RUB / USD / USDT по текущему курсу ЦБ и итог.
  Режим «Все счета» объединяет сделки: P&L пересчитывается в валюту отображения по курсу на дату сделки,
  R и нарушения лимитов берутся со своего счёта.
* Инструменты выбираются через поиск TradingView (тикер, биржа, тип, валюта, логотип), выбранные сохраняются
  локально и работают офлайн; валюта сделки подставляется из валюты инструмента.

## Принятые решения по неоднозначностям

1. **Хронология** — по дате/времени входа; при совпадении — по порядку ввода (id). Период сделки
   (день/неделя/квартал) определяется датой входа — как столбец «Дата» в Excel.
2. **Оценка сетапа** необязательна для импортированных сделок (в Excel её нет), в форме новой сделки обязательна.
   «C» запрещена всегда (ошибка валидации 422).
3. **Курс при импорте Excel**: по умолчанию пустой курс заменяется курсом по умолчанию из файла
   (как считает Excel) — так итоги совпадают с книгой. Опция «брать курс ЦБ» тоже есть.
4. **Блокировка**: новая сделка (или перенос даты) блокируется, если она попадает в *текущий* день/неделю/квартал
   и на момент её входа лимит этого периода уже превышен. В прошлых периодах — разрешено, но сделка помечается
   как нарушение.
5. **Фильтры**: «леджер» (депозит до сделки, R, лимиты) всегда считается по всем сделкам; фильтр выбирает
   подмножество для метрик и графиков. Кривая баланса по подмножеству строится от депозита до первой отобранной сделки.

## Структура репозитория

```
backend/
  app/
    main.py            FastAPI, раздача собранного фронтенда и /media
    config.py          пути (data/), константы
    db.py              engine/session, SQLite pragmas
    models.py          SQLAlchemy-модели
    schemas.py         Pydantic v2-схемы
    calc.py            ВСЕ расчёты (чистые функции, без БД)
    services/          fx (ЦБ), trades, media (миниатюры, TradingView), import_excel,
                       import_csv, export, backup, settings, search
    api/               роутеры по разделам
  alembic/             миграции
  tests/               pytest (эталон — значения из Excel)
frontend/              React + TS + Vite, ECharts, TipTap
data/                  journal.db, media/, backups/ (в .gitignore)
samples/               эталонная книга Excel
run.py                 запуск одной командой
```

## Модель данных

* `settings(key, value JSON)` — глобальные: курс USD/RUB по умолчанию, окно скользящих метрик.
* `accounts` — name, base_currency, broker, initial_deposit, limit_day/week/quarter, near_ratio, grade_risk,
  goal_week, goal_year, color, archived.
* `instruments(id, symbol, exchange, description, type, currency, logo_id, country, source)`.
* `setups(id, name, description)`, `tags(id, name, color)` — справочники.
* `trades` — id, account_id, entry_at, exit_at, instrument_id, direction (long/short), setup_id, grade (A+/A/B+/B),
  currency (RUB/USD/USDT), fx_rate_manual (₽ за $), usd_rub (применённый курс), fx_rate (в валюту счёта),
  fx_source (fixed/manual/cbr/default),
  risk_pct, entry_price, exit_price, stop_loss, volume, pnl, commission, plan_followed, comment,
  source (manual/excel/csv), import_hash (защита от дублей), created_at, updated_at.
* `trade_tags(trade_id, tag_id)`.
* `media` — id, trade_id | note_id, kind (entry/exit/htf/other/note), caption, position, file_path,
  thumb_path, width, height, source_url, link_only.
* `notes` — id, type (plan_day/plan_week/review_month/review_quarter/free), title, period_start,
  period_end, content_html, content_text, created_at, updated_at; `note_tags`, `note_trades`.
* `note_templates(type, content_html)`.
* `fx_rates(date, rate, cbr_date, fetched_at)` — кэш ЦБ.
* `csv_mappings(id, name, mapping JSON)` — шаблоны сопоставления.

## API (префикс /api)

| Раздел | Эндпоинты |
|---|---|
| Счета | `GET/POST /accounts`, `PUT/DELETE /accounts/{id}`, `GET /portfolio` |
| Инструменты | `GET /instruments/search?q=` (локально + TradingView), `GET /instruments/logo/{id}` (кэш логотипов) |
| Сделки | `GET/POST /trades`, `GET/PUT/DELETE /trades/{id}`, `GET /trades/{id}/neighbors`, `POST /trades/check` (предпроверка лимита) |
| Справочники | `GET/POST/PUT/DELETE /instruments`, `/setups`, `/tags` |
| Общее | Все запросы статистики/графиков/лимитов принимают `account_id` (пусто = все счета) и `currency` отображения |
| Настройки | `GET/PUT /settings`, `GET/PUT /templates` |
| Курс | `GET /fx/usd?date=`, `POST /fx/refresh` |
| Статистика | `GET /stats/summary`, `/stats/periods/{day|week|month|quarter|year}`, `/stats/breakdown/{field}` |
| Лимиты | `GET /limits/status`, `GET /limits/history` |
| Цели | `GET /goals` |
| Графики | `GET /charts` (все ряды одним запросом, с фильтрами) |
| Медиа | `POST /media/upload`, `POST /media/link`, `PUT/DELETE /media/{id}`, `POST /media/reorder` |
| Заметки | `GET/POST /notes`, `GET/PUT/DELETE /notes/{id}`, `GET /search` |
| Импорт | `POST /import/excel/preview`, `POST /import/excel/commit`, `POST /import/csv/preview`, `POST /import/csv/commit`, `GET/POST/DELETE /import/csv/mappings` |
| Экспорт | `GET /export/xlsx`, `GET /export/csv` |
| Бэкап | `POST /backup`, `GET /backup` (список), `GET /backup/{name}` |

## Этапы

1. Модель данных, calc.py + тесты, импорт Excel, список и форма сделки, оценки, курс ЦБ.
2. Лимиты с блокировкой, дашборд, таблицы по периодам, экспорт xlsx/csv.
3. Скриншоты: Ctrl+V, drag-and-drop, лайтбокс, TradingView.
4. Графики ECharts.
5. Заметки, шаблоны, разборы месяца/квартала, поиск.
6. Цели, импорт CSV (Notion), бэкапы, полировка, README.
