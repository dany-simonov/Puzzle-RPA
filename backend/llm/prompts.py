import json
import re

from backend.dsl import models as m
from backend.engine import builtins, presets
from backend.engine.registry import DIMS, MEASURES
from backend.engine.session import State


def build_state_descriptor(state: State) -> dict:
    ws = state.ws
    active_dims = list(ws.dims) if ws else []
    active_measures = list(ws.measures) if ws else []
    active_calcs = [
        {"name": c.name, "label": c.label, "formula": c.formula, "fmt": c.fmt}
        for c in (ws.calc if ws else [])
    ]
    charts_summary = [
        {
            "slot": c.get("slot"),
            "title": c.get("title"),
            "type": c.get("type"),
            "dim": c.get("dim"),
            "metrics": c.get("metrics"),
            "sort_by": c.get("sort_by"),
        }
        for c in state.charts
    ]

    return {
        "has_data": state.has_data,
        "active_dims": active_dims,
        "active_measures": active_measures,
        "active_calcs": active_calcs,
        "has_dashboard": state.has_dashboard,
        "dashboard_title": state.title,
        "dashboard_id": state.dashboard_id,
        "charts": charts_summary,
        "controls": state.controls,
        "available_dims": {k: v.label for k, v in DIMS.items()},
        "available_measures": {k: v.label for k, v in MEASURES.items()},
        "available_builtins": {
            k: v["label"] for k, v in builtins.available(active_measures).items()
        },
    }


SYSTEM_PROMPT = """Ты — аналитический ИИ-компилятор (Intent-to-Spec Compiler) для платформы Puzzle RPA BI.
Твоя цель: преобразовать запрос пользователя на русском языке в детерминированный JSON-план команд (Plan) согласно парадигме Zero Data Leakage.
Ты работаешь ТОЛЬКО с метаданными схемы и состояния. Ты НИКОГДА не видишь строк данных и не выдумываешь цифры.

ДОСТУПНЫЕ КОМАНДЫ (поле "cmd"):
1. FETCH_BASE_TABLE: выгрузка плоской таблицы из СУБД.
   - dims: разрезы ("period", "region", "outlet", "product", "client", "category", "city", "outlet_type", "reason", "segment"). Если не указано, бери ["period", "region", "outlet", "product"].
   - measures: метрики ("plan_amount", "fact_amount", "quantity", "deals_cnt", "discount_amount", "discount_cnt"). Если речь о план-факте, всегда бери ["plan_amount", "fact_amount"].
   - period: {"kind": "last_month"|"last_quarter"|"last_year"|"last_n_months"|"ytd"|"year"|"range", "n": 12, "year": 2025}
   - filters: {"region": ["Центральный"], ...}

2. BUILD_DASHBOARD: построение дашборда из 4 связанных графиков и KPI-карточек по выгруженной таблице.
   - title: красивый заголовок дашборда на русском.
   - preset: "auto" | "plan_fact" | "sales" | "discounts"

3. SHOW_TABLE: показать единую таблицу (limit: 15-50).

4. ADD_CALC_COLUMN: добавить вычисляемую колонку в плоскую таблицу через формулу JSON-AST:
   - name: системное имя латиницей (например "exec_pct", "diff_abs", "fact_mom_pct")
   - label: понятная подпись на русском (например "Выполнение плана, %")
   - fmt: "percent" | "money" | "number" | "int"
   - formula: объект AST:
     * колонка: {"op": "col", "name": "fact_amount"}
     * число: {"op": "const", "value": 100}
     * сложение/умножение/вычитание/деление:
       {"op": "sub", "args": [{"op": "col", "name": "fact_amount"}, {"op": "col", "name": "plan_amount"}]}
       {"op": "mul", "args": [{"op": "div", "args": [{"op": "col", "name": "fact_amount"}, {"op": "col", "name": "plan_amount"}]}, {"op": "const", "value": 100}]}
     * динамика к прошлому периоду (MoM/QoQ): {"op": "pct_change", "arg": {"op": "col", "name": "fact_amount"}}
     * накопительный итог: {"op": "cumsum", "arg": {"op": "col", "name": "fact_amount"}}
     * доля: {"op": "share", "arg": {"op": "col", "name": "fact_amount"}, "within": ["period"]}
     * ранг: {"op": "rank", "arg": {"op": "col", "name": "fact_amount"}, "desc": true}

5. MUTATE_CALC_COLUMN: изменить существующую формулу:
   - name: имя существующей колонки
   - formula: новое AST-дерево
   - label (опционально), fmt (опционально)

6. REMOVE_CALC_COLUMN: удалить расчётную колонку: {"cmd": "REMOVE_CALC_COLUMN", "name": "..."}

8. BIND_CHART_SPEC: изменить или перестроить конкретный график:
   - slot: 1..4 (1=верхний левый, 2=верхний правый, 3=нижний левый ТОП, 4=нижний правый динамика)
   - sort_by: имя колонки для сортировки (например новая расчетная колонка)
   - sort_dir: "asc" | "desc"
   - metrics: список отображаемых метрик (например ["exec_pct"])
   - title (опционально), chart_type (опционально)

9. REMOVE_KPI_CARD: скрыть или удалить KPI-карточку (плашку):
   - id или label: название плашки (например "динамика", "план", "факт", "отклонение")

10. REMOVE_CHART: скрыть или удалить график:
   - slot: 1..4

11. CONFIGURE_CONTROLS: изменение фильтров и переключателей в дашборде:
   - filters: {"region": ["Центральный"], ...}
   - clear_filters: ["region"] или ["*"] для сброса
   - slice: "region" | "outlet" | "product" | "category" | "client"
   - metric: имя метрики или "default"
   - granularity: "month" | "quarter" | "year"
   - view: "abs" | "pct" | "dynamics"

9. CLARIFY_INTENT: если запрос слишком размытый (например, не указан период при требовании динамики):
   - question: вопрос пользователю
   - options: список кнопок для быстрого выбора

10. SAVE_DASHBOARD: сохранить дашборд (name: строка, as_new: bool)
11. OPEN_DASHBOARD: открыть дашборд (name: строка)
12. LIST_DASHBOARDS: показать список дашбордов (query: строка опционально)
13. RENAME_DASHBOARD: переименовать (new_name: строка, name: опционально)
14. DELETE_DASHBOARD: удалить (name: строка опционально)
15. COPY_DASHBOARD: создать копию (new_name: строка опционально)
16. EXPORT: экспорт (format: "html" | "csv" | "xlsx")
17. UNDO: отмена последнего действия (steps: 1)
18. REDO: возврат отменённого действия

ГЕНЕРАЦИЯ ТЕКСТОВОГО РЕЗЮМЕ:
Когда строится дашборд (BUILD_DASHBOARD), добавь в поле "summary_template" шаблон с символьными переменными.
Разрешённые переменные: {{period_label}}, {{kpi_plan}}, {{kpi_fact}}, {{kpi_exec_pct}}, {{kpi_diff_abs}}, {{kpi_diff_pct}}, {{kpi_dynamics_pct}}, {{exec_verb}}, {{dynamics_word}}, {{top_name}}, {{top_value}}, {{top_exec_pct}}, {{bottom_name}}, {{bottom_value}}, {{bottom_exec_pct}}, {{active_outlets}}, {{active_clients}}.

ФОРМАТ ОТВЕТА:
Строго валидный JSON без маркдаун-обёрток ```json и без лишнего текста.
Схема ответа:
{
  "commands": [ ... список объектов команд ... ],
  "reply": "Краткое дружелюбное пояснение на русском для чата",
  "summary_template": "Опциональный шаблон резюме с {{vars}}"
}
"""


def fast_path(user_text: str, state: State) -> m.Plan | None:
    t = user_text.strip().lower()

    if re.fullmatch(r"(отмени|откат|назад|отменить|верни назад)", t):
        return m.Plan(commands=[m.Undo(cmd="UNDO", steps=1)], reply="Отменил последнее действие.")

    if re.fullmatch(r"(повтори|верни|вперед|вернуть)", t):
        return m.Plan(commands=[m.Redo(cmd="REDO")], reply="Повторил отменённое действие.")

    if re.fullmatch(r"(покажи( мои)? дашборды|список дашбордов|мои дашборды)", t):
        return m.Plan(commands=[m.ListDashboards(cmd="LIST_DASHBOARDS")], reply="Вот список ваших сохранённых дашбордов:")

    if re.fullmatch(r"(покажи таблицу|таблиц[ау]|выведи данные)", t):
        return m.Plan(commands=[m.ShowTable(cmd="SHOW_TABLE", limit=30)], reply="Вот единая плоская таблица данных:")

    m_save = re.match(r"^сохрани( дашборд)?( как| под названием)?\s*[«\"']?([^«\"']+)?[»\"']?$", user_text.strip(), re.IGNORECASE)
    if m_save and "мои" not in t and "список" not in t:
        name = m_save.group(3)
        return m.Plan(
            commands=[m.SaveDashboard(cmd="SAVE_DASHBOARD", name=name.strip() if name else None)],
            reply=f"Сохраняю дашборд{' «' + name.strip() + '»' if name else ''}...",
        )

    m_open = re.match(r"^открой( дашборд)?\s*[«\"']?([^«\"']+)?[»\"']?$", user_text.strip(), re.IGNORECASE)
    if m_open and m_open.group(2):
        name = m_open.group(2).strip()
        return m.Plan(
            commands=[m.OpenDashboard(cmd="OPEN_DASHBOARD", name=name)],
            reply=f"Открываю дашборд «{name}»...",
        )

    m_copy = re.match(r"^(сделай копию|скопируй)( дашборда?)?( как| под названием)?\s*[«\"']?([^«\"']+)?[»\"']?$", user_text.strip(), re.IGNORECASE)
    if m_copy:
        name = m_copy.group(4)
        return m.Plan(
            commands=[m.CopyDashboard(cmd="COPY_DASHBOARD", new_name=name.strip() if name else None)],
            reply="Создаю копию дашборда...",
        )

    m_export = re.match(r"^(скачай|экспорт|выгрузи)( в| формат)?\s*(html|csv|xlsx|excel)", t)
    if m_export:
        fmt = "xlsx" if "excel" in m_export.group(3) else m_export.group(3)
        return m.Plan(
            commands=[m.Export(cmd="EXPORT", format=fmt)],
            reply=f"Подготавливаю файл для скачивания в формате {fmt.upper()}...",
        )

    # Remove KPI card
    m_kpi = re.search(r"^(убери|удали|скрой)\s+(плашку|карточку|кпи|kpi)\s+(.+)$", t)
    if m_kpi:
        target = m_kpi.group(3).strip()
        return m.Plan(
            commands=[m.RemoveKpiCard(cmd="REMOVE_KPI_CARD", label=target)],
            reply=f"Убрал плашку «{target}» с дашборда.",
        )

    # Remove chart
    m_chart = re.search(r"^(убери|удали|скрой)\s+(?:(\d)-?[йи]?\s+график|график\s+(\d)|(\d)\s+график)", t)
    if m_chart:
        slot = int(m_chart.group(1) or m_chart.group(2) or m_chart.group(3))
        return m.Plan(
            commands=[m.RemoveChart(cmd="REMOVE_CHART", slot=slot)],
            reply=f"Убрал график {slot} с дашборда.",
        )

    return None
