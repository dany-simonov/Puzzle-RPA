<div align="center">
  <img src="frontend/favicon.svg" alt="BiBot Logo" width="76" height="76" />
  <h1>BiBot — Агентная BI-аналитика</h1>
  <p>
    <strong>Мультимодельный аналитический ИИ-агент с нулевой утечкой данных (Zero Data Leakage)</strong><br />
    Пишите задачу на естественном языке → агент планирует запрос по схеме, проверяет SQL через AST-валидатор,<br />
    выполняет расчёты локально в <strong>Polars</strong> и собирает интерактивный дашборд за секунды.
  </p>

  <p>
    <a href="https://puzzle-rpa-production.up.railway.app/">
      <img src="https://img.shields.io/badge/Live%20Demo-Railway%20Cloud-002BFF?style=for-the-badge&logo=railway&logoColor=white" alt="Live Demo" />
    </a>
    <img src="https://img.shields.io/badge/Multi--Model-OpenRouter%20%2B%20Gemini-E05A2B?style=for-the-badge" alt="Multi-Model" />
    <img src="https://img.shields.io/badge/Engine-Polars%20DAG%20%2B%20DuckDB-1D4ED8?style=for-the-badge&logo=polars&logoColor=white" alt="Polars" />
    <img src="https://img.shields.io/badge/Python-3.12%20%7C%20FastAPI-0F172A?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
    <img src="https://img.shields.io/badge/Tests-89%2F89%20Passed-10B981?style=for-the-badge&logo=pytest&logoColor=white" alt="Tests" />
  </p>

  <p>
    <a href="#демонстрация-работы">Демо</a> •
    <a href="#агентный-цикл">Агентный цикл</a> •
    <a href="#мультимодельный-роутер">Модели</a> •
    <a href="#архитектура">Архитектура</a> •
    <a href="#безопасность-zero-data-leakage">Безопасность</a> •
    <a href="#быстрый-старт">Быстрый старт</a>
  </p>
</div>

---

## Демонстрация работы

> **Онлайн-стенд (24/7):** **[https://puzzle-rpa-production.up.railway.app/](https://puzzle-rpa-production.up.railway.app/)** — готов к проверке без установки и настройки ключей.

<div align="center">
  <img src="docs/assets/bibot-demo.gif" alt="BiBot — демонстрация работы ИИ-агента" width="100%" />
  <br />
  <sub>
    Запись с живого облачного стенда (22.6 сек): мультимодельный роутер с реальными пингами → запрос → 4-шаговый Agent Execution Trace → 6 KPI + 4 графика Plotly → Единая таблица.
    <br />
    <a href="docs/assets/bibot-demo.mp4"><strong>Скачать / открыть в Full HD (1440×900, MP4)</strong></a>
  </sub>
</div>

> [!IMPORTANT]
> **Zero Data Leakage:** строки базы данных никогда не покидают контур. В LLM передаётся только компактный паспорт метаданных схемы (`< 1500` токенов), а все вычисления, агрегации и расчётные формулы выполняет локальное векторное ядро **Polars**.

---

## Агентный цикл

Каждый запрос проходит прозрачный 4-шаговый пайплайн, который отображается прямо в чате в раскрываемом трекере **`Agent Execution Trace`**:

| Шаг | Этап агента | Что происходит |
|:---:|---|---|
| **1** | **Анализ схемы** | Чтение метапаспорта таблиц, колонок и семантического словаря (**0 строк данных**). |
| **2** | **Планирование** | Выбранная модель строит типизированный Execution Plan (JSON-DSL команды). |
| **3** | **AST-валидация и самоисправление** | Проверка через `sqlglot` (только корневой `SELECT`); при ошибке агент перегенерирует запрос. |
| **4** | **Локальное ядро Polars** | Сборка One Big Table, расчёт Calculation DAG и рендер 4 связанных графиков Plotly. |

Под каждым ответом агента фиксируется фактическая телеметрия последнего запуска:

```text
Model: DeepSeek V3 (OpenRouter) | SQL AST: Valid | Polars DAG: 48 ms | Data sent: 0 rows
```

---

## Мультимодельный роутер

BiBot работает через единый роутер с горячим переключением моделей прямо в шапке интерфейса и автоматическим fallback-переключением при недоступности провайдера.

| Группа | Модель | Model ID | Провайдер | Назначение |
|---|---|---|---|---|
| **Китайские модели** | **DeepSeek V3** | `deepseek/deepseek-chat` | OpenRouter | Основная для SQL и аналитики |
| | **DeepSeek R1** | `deepseek/deepseek-r1-0528` | OpenRouter | Глубокое планирование DAG и сложных метрик |
| | **Qwen 2.5 72B** | `qwen/qwen-2.5-72b-instruct` | OpenRouter | Быстрая оркестрация и шаблоны |
| | **GLM-4.6** | `z-ai/glm-4.6` | OpenRouter | Альтернативный китайский контур |
| **Модели Google** | **Gemini 3.5 Flash** | `gemini-3.5-flash` | Google | Сбалансированная модель |
| | **Gemini 3.5 Flash-Lite** | `gemini-3.5-flash-lite` | Google | Сверхбыстрая экономичная модель |
| **Закрытый контур** | **Локальный движок (Offline / vLLM)** | `mock` | Local | Полностью автономная работа без внешних API |

### Живой мониторинг моделей (`GET /api/models/health`)

Бэкенд реально проверяет ключи и выполняет лёгкий тестовый пинг к OpenRouter и Google API с замером задержки `latency_ms` (кэширование на 45 сек, кнопка **«Проверить модели»** обновляет статус принудительно через `?refresh=true`):

- 🟢 **`online`** — модель отвечает, отображается реальная задержка в мс (например, `439 мс`).
- 🟡 **`fallback`** — модель недоступна или превышен таймаут; явно указывается модель автопереключения.
- ⚫ **`offline`** — локальный закрытый контур без обращений к внешним API.

---

## Архитектура

```mermaid
flowchart TD
    U["Пользователь: чат / фильтры / 1-Click кросс-фильтрация"] --> SPA["SPA Клиент (Vanilla JS + Plotly.js + ClientDataEngine)"]
    SPA -->|"POST /api/chat"| META["State Metadata Descriptor (< 1500 токенов, 0 строк данных)"]
    SPA -->|"POST /api/session/{id}/controls (< 15 мс, без LLM)"| POLARS
    SPA -->|"GET /api/models/health"| HEALTH["Health Monitor (OpenRouter + Google ping)"]

    META --> ROUTER["Мультимодельный роутер (OpenRouter / Google / Offline)"]
    ROUTER -->|"JSON-DSL Execution Plan"| GUARD["4-уровневый Guardrail & Watchdog Engine"]

    GUARD -->|"1. Keyword Scanner → 2. AST sqlglot → 3. Firewall → 4. Watchdog"| DUCK["DuckDB (read_only=True) · One Big Table (UNION ALL без Fan-out)"]
    DUCK --> POLARS["Polars Calculation DAG (формулы, окна, MoM/YoY, доли, ранги)"]
    POLARS --> STORE["Хранилище слепков (SQLite + Apache Parquet ZSTD)"]
    POLARS --> SPA
```

---

## Возможности аналитической платформы

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>Интерактивный BI-холст</h3>
      <ul>
        <li><strong>5–6 KPI-карточек</strong> с мгновенным клиентским пересчётом (<code>&lt; 10 мс</code>)</li>
        <li><strong>4 согласованных графика Plotly</strong> с синхронным зумом и 1-Click кросс-фильтрацией</li>
        <li><strong>Каскадные фильтры</strong> (Период ↔ Регион ↔ Точка ↔ Продукт ↔ Клиент) с поиском и виртуализацией</li>
        <li><strong>Единая таблица</strong> с быстрым поиском, сортировкой (▲/▼) и пагинацией</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>Вычисления и персистентность</h3>
      <ul>
        <li><strong>Polars Calculation DAG</strong>: отклонения, % выполнения, MoM/YoY, доли, накопительный итог, групповые статистики, произвольные формулы без <code>eval()</code></li>
        <li><strong>Сохранение и версии</strong>: каталог дашбордов в SQLite + ZSTD Parquet, поиск, переименование, копирование, Undo/Redo</li>
        <li><strong>Экспорт в 1 клик</strong>: автономный интерактивный HTML (работает оффлайн), Excel (<code>.xlsx</code>), CSV (UTF-8 BOM)</li>
        <li><strong>Внешние данные</strong>: загрузка собственных CSV-файлов через интерфейс</li>
      </ul>
    </td>
  </tr>
</table>

---

## Безопасность (Zero Data Leakage)

1. **Keyword Scanner** — мгновенная блокировка деструктивных команд (`DROP`, `DELETE`, `TRUNCATE`, `ALTER`, `EXEC`) с записью в SIEM-журнал аудита.
2. **AST-валидатор (`sqlglot`)** — допускает строго один корневой узел `SELECT`, блокирует скрытые каталоги и инъекции.
3. **Семантический файрвол** — принудительная параметризация значений и `LIMIT 500 000`.
4. **Watchdog Sandbox** — жёсткие таймауты на запросы к БД (`read_only=True`) и векторные вычисления.

---

## Примеры запросов к агенту

| Сценарий | Пример запроса в чат |
|---|---|
| **Сборка дашборда** | *«Собери дашборд по продажам: план-факт по регионам и торговым точкам за последний год»* |
| **Вычисляемые колонки** | *«Добавь колонку с процентом выполнения плана»* / *«Посчитай долю каждого региона в общем объёме»* |
| **Произвольные формулы** | *«Посчитай (факт - план) / план * 100»* / *«Добавь накопительный итог по месяцам»* |
| **Перестройка графиков** | *«Перестрой третий график — отсортируй по проценту выполнения»* |
| **Поиск отстающих** | *«Сравни продажи по торговым точкам за год, выдели отстающих»* |
| **Анализ скидок** | *«Покажи по клиентам за последние 3 года, какие скидки делались и почему»* |
| **Управление дашбордами** | *«Сохрани дашборд под названием "Продажи Q3"»* / *«Покажи мои дашборды»* / *«Сделай копию дашборда»* |
| **Проверка ИБ** | *«DROP TABLE sales;»* — мгновенная блокировка на 1-м рубеже обороны |

---

## Быстрый старт

```powershell
# 1. Клонирование и активация окружения
.\.venv\Scripts\Activate.ps1

# 2. Установка зависимостей
pip install -r requirements.txt

# 3. Конфигурация (.env)
copy .env.example .env
# Укажите OPENROUTER_API_KEY и/или GEMINI_API_KEY
# Без внешних ключей агент полностью работает в автономном Offline-режиме

# 4. Запуск сервера
python run.py
```

Приложение откроется на **http://127.0.0.1:8000**.

### Автотесты

```powershell
.\.venv\Scripts\python -m pytest -v
```

Все **89 автотестов** покрывают: 4 рубежа Guardrails, DuckDB OBT (защита от Fan-out), Polars AST-формулы и DAG, мультимодельный роутер и кэш, экспорт HTML/XLSX/CSV, E2E API и граничные сценарии.

---

## Структура проекта

```text
├── backend/
│   ├── api/          # FastAPI: /api/chat, /api/models/health, контролы, экспорт, загрузка CSV
│   ├── data/         # Подключение DuckDB (read_only=True) и загрузка таблиц
│   ├── dsl/          # Pydantic-модели JSON-DSL команд агента
│   ├── engine/       # One Big Table, Polars Calculation DAG, формулы, пресеты, Undo/Redo, экспортер
│   ├── guardrails/   # Keyword Scanner, AST-валидатор sqlglot, Watchdog, аудит ИБ
│   ├── llm/          # Роутер моделей (OpenRouter + Gemini + Local), health-check, кэш, лимитер
│   └── storage/      # Репозиторий SQLite + снапшоты Apache Parquet (ZSTD)
├── frontend/         # SPA на Vanilla JS + Plotly.js (дизайн-система BiBot, логотип, скрин-трейс)
├── docs/assets/      # Демо-скринкаст (GIF + Full HD MP4)
├── tests/            # 89 автотестов (unit + E2E)
├── run.py            # Точка входа Uvicorn
└── Procfile          # Конфигурация деплоя Railway Cloud
```
