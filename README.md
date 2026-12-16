# BiBot — Агентная BI-аналитика

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Railway%20Cloud-002BFF?style=for-the-badge&logo=railway&logoColor=white)](https://puzzle-rpa-production.up.railway.app/)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-1D4ED8?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-0F172A?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Polars](https://img.shields.io/badge/Polars-DAG%20Engine-E05A2B?style=for-the-badge&logo=polars&logoColor=white)](https://pola.rs)
[![OpenRouter](https://img.shields.io/badge/Multi--Model-OpenRouter%20%2B%20Gemini-10B981?style=for-the-badge)](https://openrouter.ai)
[![Tests](https://img.shields.io/badge/Tests-89%2F89%20Passed-10B981?style=for-the-badge&logo=pytest&logoColor=white)](tests/)

**BiBot** — мультимодельный аналитический ИИ-агент для диалоговой BI-аналитики. Пользователь формулирует задачу на естественном языке, а агент самостоятельно планирует запрос по схеме данных, валидирует SQL через AST-парсер, выполняет расчёты локально в ядре **Polars** и собирает интерактивный дашборд с KPI-карточками, 4 согласованными графиками Plotly, каскадными фильтрами и версионированием.

> **Zero Data Leakage:** строки базы данных не покидают контур. В LLM передаётся исключительно компактное метаописание схемы (< 1500 токенов), все вычисления и агрегации выполняет локальное векторное ядро Polars.

---

## Ключевые возможности

- **Агентный цикл с прозрачной трассировкой (`Agent Execution Trace`):**
  1. `Анализ схемы` — чтение метапаспорта таблиц без единой строки коммерческих данных.
  2. `Планирование` — построение типизированного Execution Plan (JSON-DSL) выбранной моделью.
  3. `AST-валидация и самоисправление` — проверка через `sqlglot` (только корневой `SELECT`); при ошибке агент перегенерирует запрос.
  4. `Локальное ядро Polars` — векторный расчёт метрик (Calculation DAG) и рендер интерактивных Plotly-графиков.
- **Телеметрия каждого запуска:** в чате под каждым ответом фиксируется фактический исполнитель и время расчёта:
  `Model: DeepSeek V3 (OpenRouter) | SQL AST: Valid | Polars DAG: 12 ms | Data sent: 0 rows`.
- **Мультимодельный роутер с живым мониторингом (`/api/models/health`):** переключение на лету между китайскими моделями (DeepSeek V3/R1, Qwen 2.5 72B, GLM-4.6 через OpenRouter), моделями Google Gemini и автономным локальным контуром (Offline / vLLM) с автоматическим fallback.
- **Интерактивный BI-холст:** 5–6 KPI-карточек, 4 связанных графика с синхронным зумом и 1-Click кросс-фильтрацией, каскадные фильтры с поиском и виртуализацией, единая таблица с поиском/сортировкой/пагинацией, вычисляемые колонки на естественном языке (отклонения, %, MoM/YoY, доли, накопительный итог, групповые статистики, произвольные формулы).
- **Персистентность и экспорт:** сохранение дашбордов и версий (SQLite + ZSTD Parquet), Undo/Redo, экспорт в автономный HTML (работает оффлайн), форматированный Excel (`.xlsx`) и CSV (UTF-8 BOM), загрузка пользовательских CSV-таблиц.

---

## Мультимодельный роутер

| Группа | Модель | Model ID | Провайдер | Назначение |
|---|---|---|---|---|
| **Китайские модели** | DeepSeek V3 | `deepseek/deepseek-chat` | OpenRouter | Основная для SQL и аналитики |
| | DeepSeek R1 | `deepseek/deepseek-r1-0528` | OpenRouter | Глубокое планирование DAG и сложных метрик |
| | Qwen 2.5 72B | `qwen/qwen-2.5-72b-instruct` | OpenRouter | Быстрая оркестрация и шаблоны |
| | GLM-4.6 | `z-ai/glm-4.6` | OpenRouter | Альтернативный китайский контур |
| **Модели Google** | Gemini 3.5 Flash | `gemini-3.5-flash` | Google | Быстрая сбалансированная модель |
| | Gemini 3.5 Flash-Lite | `gemini-3.5-flash-lite` | Google | Сверхбыстрая экономичная модель |
| **Закрытый контур** | Локальный движок (Offline / vLLM) | `mock` | Local | Автономная работа без внешних API |

### Реальная проверка статуса (`GET /api/models/health`)

Бэкенд проверяет наличие ключей и выполняет реальный лёгкий пинг к OpenRouter и Google Gemini API с замером задержки (`latency_ms`) и кэшированием на 45 секунд (`?refresh=true` для принудительного обновления):

- `online` — модель реально отвечает, отображается задержка в мс;
- `fallback` — модель недоступна или ключ не задан, явно указывается резервная модель автопереключения;
- `offline` — локальный контур без внешних API.

---

## Архитектура

```text
[Пользователь: чат / фильтры / кросс-фильтрация на графиках]
        │
        ▼
[SPA Клиент (Vanilla JS + Plotly.js)]
        ├── ClientDataEngine (< 10 мс пересчёт KPI на клиенте)
        ├── Виртуализированные каскадные фильтры (Регион ↔ Точка ↔ Продукт ↔ Клиент)
        ├── Agent Execution Trace + телеметрия последнего запуска
        └── Мультимодельный селектор с живыми статусами и пингом
        │
        │  POST /api/chat | POST /api/session/{id}/controls | GET /api/models/health
        ▼
[Слой метаданных (State Metadata Descriptor < 1500 токенов, 0 строк данных)]
        │
        ▼
[Мультимодельный LLM-роутер (OpenRouter / Google Gemini / Offline Engine)]
        │  JSON-DSL: FETCH_BASE_TABLE, ADD_CALC_COLUMN, BIND_CHART_SPEC, ...
        ▼
[4-уровневый Guardrail & Watchdog Engine]
        ├── 1. Keyword Scanner (DROP, DELETE, TRUNCATE, ALTER, exec)
        ├── 2. AST Validator (sqlglot: только корневой SELECT)
        ├── 3. Семантический файрвол + LIMIT 500 000
        └── 4. Watchdog Sandbox с жёсткими таймаутами
        │
        ▼
[Локальное ядро данных (DuckDB read-only + Polars Calculation DAG)]
        ├── One Big Table (UNION ALL без Fan-out)
        └── Компиляция AST-формул в Polars Expressions без eval()/exec()
        │
        ▼
[Хранилище слепков (SQLite + Apache Parquet ZSTD)]
```

---

## Примеры запросов к агенту

- *«Собери дашборд по продажам: план-факт по регионам и торговым точкам за последний год»*
- *«Добавь колонку с процентом выполнения плана»*
- *«Посчитай долю каждого региона в общем объёме»*
- *«Добавь накопительный итог по месяцам»*
- *«Посчитай (факт - план) / план * 100»*
- *«Перестрой третий график — отсортируй по проценту выполнения»*
- *«Сравни продажи по торговым точкам за год, выдели отстающих»*
- *«Покажи по клиентам за последние 3 года, какие скидки делались и почему»*
- *«Сохрани дашборд под названием "Продажи Q3"»* / *«Покажи мои дашборды»*
- *«DROP TABLE sales;»* — демонстрация мгновенной блокировки на 1-м рубеже ИБ и записи в журнал аудита.

---

## Быстрый старт

```powershell
# 1. Активация виртуального окружения
.\.venv\Scripts\Activate.ps1

# 2. Установка зависимостей
pip install -r requirements.txt

# 3. Настройка переменных окружения
copy .env.example .env
# Укажите OPENROUTER_API_KEY и/или GEMINI_API_KEY (без ключей доступен Offline-режим)

# 4. Запуск сервера
python run.py
```

Приложение откроется по адресу **http://127.0.0.1:8000**.

---

## Автотесты

```powershell
.\.venv\Scripts\python -m pytest -v
```

Покрыты: 4 рубежа Guardrails, DuckDB OBT (защита от Fan-out), Polars AST-формулы и DAG, семантический реестр, мультимодельный роутер и кэш, экспорт HTML/XLSX/CSV, E2E API и граничные сценарии (89 тестов).

---

## Структура проекта

| Путь | Назначение |
|---|---|
| `backend/api/` | FastAPI-эндпоинты: чат, контролы, `/api/models/health`, дашборды, экспорт, загрузка CSV |
| `backend/llm/` | Роутер моделей (`registry.py`, `client.py`), мониторинг (`health.py`), кэш, лимитер, оффлайн-компилятор |
| `backend/guardrails/` | Keyword Scanner, AST-валидатор `sqlglot`, Watchdog, SIEM-журнал аудита |
| `backend/engine/` | OBT-витрина, Polars Calculation DAG, формулы, пресеты, сессии Undo/Redo, экспортер |
| `backend/storage/` | Репозиторий SQLite + снапшоты Apache Parquet (ZSTD) |
| `frontend/` | SPA на Vanilla JS + Plotly.js (корпоративная дизайн-система BiBot) |
| `tests/` | 89 автотестов (unit + E2E) |
