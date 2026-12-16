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


SYSTEM_PROMPT = """Ты — аналитический ИИ-компилятор (Intent-to-Spec Compiler) для платформы BiBot (агентная BI-аналитика).
Твоя цель: преобразовать запрос пользователя на русском языке в детерминированный JSON-план команд (Plan) согласно парадигме Zero Data Leakage.
Ты работаешь ТОЛЬКО с метаданными схемы и состояния. Ты НИКОГДА не видишь строк данных и не выдумываешь цифры.

ДОСТУПНЫЕ КОМАНДЫ (поле "cmd"):
1. FETCH_BASE_TABLE: выгрузка плоской таблицы из СУБД.
   - dims: разрезы ("period", "region", "outlet", "product", "client", "category", "city", "outlet_type", "contract", "contract_status", "payment_terms", "reason", "segment"). Если не указано, бери ["period", "region", "outlet", "product", "contract"].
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
   - last_period (опционально для 2-го графика структуры: false = за весь период суммарно, true = только за последний период)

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

    # 0. Slot Filling: Answers to clarify options (NEW-08)
    if re.fullmatch(r"за\s+год\s+по\s+регионам", t):
        return m.Plan(
            commands=[
                m.FetchBaseTable(
                    cmd="FETCH_BASE_TABLE",
                    dims=["period", "region", "outlet"],
                    measures=["plan_amount", "fact_amount"],
                    period=m.PeriodSpec(kind="last_year", n=12),
                ),
                m.BuildDashboard(cmd="BUILD_DASHBOARD", title="План-факт продаж за год (по регионам)"),
                m.ConfigureControls(cmd="CONFIGURE_CONTROLS", slice="region"),
            ],
            reply="Построил дашборд план-факта продаж за год в разрезе регионов.",
            summary_template="План за год {{exec_verb}} на {{kpi_exec_pct}}%: факт {{kpi_fact}} при плане {{kpi_plan}} (отклонение {{kpi_diff_abs}}). Лидер по продажам — {{top_name}} ({{top_value}}). Динамика к прошлому периоду: {{dynamics_word}} {{kpi_dynamics_pct}}.",
        )

    if re.fullmatch(r"за\s+квартал\s+по\s+точкам", t):
        return m.Plan(
            commands=[
                m.FetchBaseTable(
                    cmd="FETCH_BASE_TABLE",
                    dims=["period", "region", "outlet"],
                    measures=["plan_amount", "fact_amount"],
                    period=m.PeriodSpec(kind="last_quarter", n=3),
                ),
                m.BuildDashboard(cmd="BUILD_DASHBOARD", title="План-факт продаж за квартал (по торговым точкам)"),
                m.ConfigureControls(cmd="CONFIGURE_CONTROLS", slice="outlet"),
            ],
            reply="Построил дашборд план-факта продаж за квартал в разрезе торговых точек.",
            summary_template="План за квартал {{exec_verb}} на {{kpi_exec_pct}}%: факт {{kpi_fact}} при плане {{kpi_plan}}. Лидер — {{top_name}} ({{top_value}}).",
        )

    if re.fullmatch(r"за\s+месяц\s+по\s+продуктам", t):
        return m.Plan(
            commands=[
                m.FetchBaseTable(
                    cmd="FETCH_BASE_TABLE",
                    dims=["period", "product"],
                    measures=["plan_amount", "fact_amount"],
                    period=m.PeriodSpec(kind="last_month", n=1),
                ),
                m.BuildDashboard(cmd="BUILD_DASHBOARD", title="План-факт продаж за месяц (по продуктам)"),
                m.ConfigureControls(cmd="CONFIGURE_CONTROLS", slice="product"),
            ],
            reply="Построил дашборд план-факта продаж за месяц в разрезе продуктов.",
            summary_template="План за месяц {{exec_verb}} на {{kpi_exec_pct}}%: факт {{kpi_fact}} при плане {{kpi_plan}}. Лидер — {{top_name}} ({{top_value}}).",
        )

    # Slot Filling Clarification for underspecified requests (NEW-08)
    vague_patterns = [
        r"^покажи\s+продажи$",
        r"^собери\s+отчет$",
        r"^собери\s+отчёт$",
        r"^сделай\s+отчет$",
        r"^сделай\s+отчёт$",
        r"^построй\s+дашборд$",
        r"^собери\s+дашборд$",
        r"^продажи$",
        r"^отчет$",
        r"^отчёт$",
    ]
    if any(re.match(pat, t) for pat in vague_patterns):
        return m.Plan(
            commands=[
                m.ClarifyIntent(
                    cmd="CLARIFY_INTENT",
                    question="Уточните, за какой период и в каком разрезе построить дашборд?",
                    options=[
                        "За год по регионам",
                        "За квартал по точкам",
                        "За месяц по продуктам",
                    ],
                )
            ],
            reply="Уточните, за какой период и в каком разрезе построить дашборд?",
        )

    # Search dashboards by query (NEW-06)
    if any(w in t for w in ("найди", "поиск")) and "дашборд" in t:
        m_find = re.search(r"(?:найди|поиск)\s+дашборд[а-я]*(?:\s+(?:про|по|о|на\s+тему))?\s*([^\n\r]+)", t)
        q = None
        if m_find and m_find.group(1):
            q = re.sub(r"^(?:про|по|о)\s+", "", m_find.group(1).strip()).strip("«»\"' ").strip()
        if not q:
            q = "скидки" if "скидк" in t else ("продажи" if "продаж" in t else "")
        return m.Plan(
            commands=[m.ListDashboards(cmd="LIST_DASHBOARDS", query=q)],
            reply=f"Ищу сохранённые дашборды по запросу «{q}»...",
        )

    # Copy dashboard (NEW-05) - must precede general list
    if any(w in t for w in ("копи", "дубликат", "склонируй")) and "дашборд" in t:
        m_copy = re.search(r"(?:копи[юя]|дубликат|склонируй)(?:\s+дашборда?)?(?:\s+(?:с\s+названием|как|в))?\s*[«\"']?([^«\"']+)?[»\"']?$", user_text.strip(), re.IGNORECASE)
        new_name = None
        if m_copy and m_copy.group(1):
            cl = m_copy.group(1).strip("«»\"' ").strip()
            if cl.lower() not in ("дашборда", "дашборд", "текущего", "отчета"):
                new_name = cl
        return m.Plan(
            commands=[m.CopyDashboard(cmd="COPY_DASHBOARD", new_name=new_name)],
            reply=f"Создал копию дашборда{' «' + new_name + '»' if new_name else ''}.",
        )

    # Rename dashboard (NEW-04)
    m_rename = re.search(r"переименуй(?:\s+дашборд)?(?:\s+(?:в|на))?\s*[«\"']?([^«\"']+)?[»\"']?$", user_text.strip(), re.IGNORECASE)
    if m_rename and m_rename.group(1):
        new_name = m_rename.group(1).strip("«»\"' ").strip()
        return m.Plan(
            commands=[m.RenameDashboard(cmd="RENAME_DASHBOARD", new_name=new_name)],
            reply=f"Переименовал дашборд в «{new_name}».",
        )

    if re.fullmatch(r"(отмени|откат|назад|отменить|верни назад)", t):
        return m.Plan(commands=[m.Undo(cmd="UNDO", steps=1)], reply="Отменил последнее действие.")

    if re.fullmatch(r"(повтори|верни|вперед|вернуть)", t):
        return m.Plan(commands=[m.Redo(cmd="REDO")], reply="Повторил отменённое действие.")

    # List dashboards (BUG-01) - explicit match
    if re.search(r"\b(?:покажи|список|мои|открой\s+каталог)\b.*\bдашборд", t) and not any(w in t for w in ("копи", "сделай", "дубликат", "переименуй", "удали", "найди", "поиск")):
        return m.Plan(commands=[m.ListDashboards(cmd="LIST_DASHBOARDS")], reply="Вот список ваших сохранённых дашбордов:")

    if re.fullmatch(r"(покажи таблицу|таблиц[ау]|выведи данные)", t):
        return m.Plan(commands=[m.ShowTable(cmd="SHOW_TABLE", limit=30)], reply="Вот единая плоская таблица данных:")

    # Remove calculated column (BUG-05) - must precede general deletes
    if any(w in t for w in ("удали", "убери", "отмени", "скрой")) and any(w in t for w in ("колонк", "столбец", "расчет", "вычислени")):
        target_col = None
        if state.ws and state.ws.calc:
            for c in reversed(state.ws.calc):
                if c.name in t or c.label.lower() in t:
                    target_col = c.name
                    break
            if not target_col:
                target_col = state.ws.calc[-1].name
        if not target_col:
            target_col = "diff_abs"
        return m.Plan(
            commands=[m.RemoveCalcColumn(cmd="REMOVE_CALC_COLUMN", name=target_col)],
            reply=f"Удалил расчётную колонку «{target_col}» из таблицы.",
        )

    # Share of total (BUG-02) - must precede region filter!
    if ("долю" in t or "доля" in t or "доли" in t) and any(w in t for w in ("объем", "итог", "общ", "каждого", "регион")):
        return m.Plan(
            commands=[
                m.AddCalcColumn(
                    cmd="ADD_CALC_COLUMN",
                    name="share_pct",
                    label="Доля в общем объеме, %",
                    fmt="percent",
                    formula={"op": "share", "arg": {"op": "col", "name": "fact_amount"}, "within": []},
                )
            ],
            reply="Посчитал долю каждого региона в общем объеме продаж и добавил колонку «Доля в общем объеме, %» в таблицу.",
        )

    # Cumulative sum (BUG-03)
    if any(w in t for w in ("накопительн", "нарастающ", "кумулятив")):
        return m.Plan(
            commands=[
                m.AddCalcColumn(
                    cmd="ADD_CALC_COLUMN",
                    name="cumulative_fact",
                    label="Накопительный итог (факт), ₽",
                    fmt="money",
                    formula={"op": "cumsum", "arg": {"op": "col", "name": "fact_amount"}},
                )
            ],
            reply="Рассчитал и добавил колонку «Накопительный итог (факт), ₽» в единую таблицу.",
        )

    # Explicit arithmetic formula (BUG-04)
    if "(факт - план)" in t or "(fact - plan)" in t or ("факт - план" in t and "план" in t):
        return m.Plan(
            commands=[
                m.AddCalcColumn(
                    cmd="ADD_CALC_COLUMN",
                    name="diff_pct",
                    label="Отклонение от плана, %",
                    fmt="percent",
                    formula={
                        "op": "mul",
                        "args": [
                            {
                                "op": "div",
                                "args": [
                                    {
                                        "op": "sub",
                                        "args": [
                                            {"op": "col", "name": "fact_amount"},
                                            {"op": "col", "name": "plan_amount"},
                                        ],
                                    },
                                    {"op": "col", "name": "plan_amount"},
                                ],
                            },
                            {"op": "const", "value": 100},
                        ],
                    },
                )
            ],
            reply="Рассчитал формулу ((факт - план) / план * 100) и добавил колонку «Отклонение от плана, %» в таблицу.",
        )

    # Group statistics from TZ: среднее, медиана, min/max по группе
    if any(w in t for w in ("средн", "медиан", "min", "мин", "max", "макс")) and any(w in t for w in ("групп", "посчитай", "рассчитай", "добавь", "вычисли", "найди")):
        active_slice = (state.controls.get("slice") if state else None) or "region"
        within_dim = [active_slice]
        cmds = []
        labels_added = []
        is_all = ("средн" in t and "медиан" in t) or ("min" in t and "max" in t and "средн" in t) or ("min/max" in t) or ("мин/макс" in t)

        if "средн" in t or is_all:
            cmds.append(m.AddCalcColumn(
                cmd="ADD_CALC_COLUMN",
                name="avg_fact",
                label="Среднее по группе, ₽",
                fmt="money",
                formula={"op": "group_stat", "arg": {"op": "col", "name": "fact_amount"}, "stat": "mean", "within": within_dim},
            ))
            labels_added.append("среднее")

        if "медиан" in t or is_all:
            cmds.append(m.AddCalcColumn(
                cmd="ADD_CALC_COLUMN",
                name="median_fact",
                label="Медиана по группе, ₽",
                fmt="money",
                formula={"op": "group_stat", "arg": {"op": "col", "name": "fact_amount"}, "stat": "median", "within": within_dim},
            ))
            labels_added.append("медиана")

        if "min" in t or "мин" in t or is_all:
            cmds.append(m.AddCalcColumn(
                cmd="ADD_CALC_COLUMN",
                name="min_fact",
                label="Минимум по группе, ₽",
                fmt="money",
                formula={"op": "group_stat", "arg": {"op": "col", "name": "fact_amount"}, "stat": "min", "within": within_dim},
            ))
            labels_added.append("минимум")

        if "max" in t or "макс" in t or is_all:
            cmds.append(m.AddCalcColumn(
                cmd="ADD_CALC_COLUMN",
                name="max_fact",
                label="Максимум по группе, ₽",
                fmt="money",
                formula={"op": "group_stat", "arg": {"op": "col", "name": "fact_amount"}, "stat": "max", "within": within_dim},
            ))
            labels_added.append("максимум")

        if cmds:
            return m.Plan(
                commands=cmds,
                reply=f"Рассчитал групповые статистики ({', '.join(labels_added)}) по разрезу «{active_slice}» и добавил колонки в единую таблицу.",
            )

    # Highlight lagging outlets (TZ example)
    if any(w in t for w in ("отстающ", "худш")) or ("выдели" in t and ("точк" in t or "outlet" in t)):
        period_kind = "last_year"
        period_n = 12
        year_num = None
        m_yr = re.search(r"(\b20\d{2}\b)\s*г(?:од)?", t) or re.search(r"за\s*(\b20\d{2}\b)", t)
        if m_yr:
            period_kind = "year"
            year_num = int(m_yr.group(1))

        chart3_spec = m.BindChartSpec(
            cmd="BIND_CHART_SPEC",
            slot=3,
            chart_type="hbar",
            title="Отстающие торговые точки (% выполнения плана)",
            metrics=["exec_pct"],
            sort_by="exec_pct",
            sort_dir="asc",
            top_n=10,
        )

        if not (state and state.has_dashboard):
            cmds = [
                m.FetchBaseTable(
                    cmd="FETCH_BASE_TABLE",
                    dims=["period", "region", "outlet"],
                    measures=["plan_amount", "fact_amount"],
                    period=m.PeriodSpec(kind=period_kind, year=year_num, n=period_n),
                ),
                m.BuildDashboard(cmd="BUILD_DASHBOARD", title="Сравнение продаж по торговым точкам", preset="plan_fact"),
                m.ConfigureControls(cmd="CONFIGURE_CONTROLS", slice="outlet"),
                chart3_spec,
            ]
        else:
            cmds = [
                m.ConfigureControls(cmd="CONFIGURE_CONTROLS", slice="outlet"),
                chart3_spec,
            ]
        return m.Plan(
            commands=cmds,
            reply="Сравнил продажи по торговым точкам и выделил отстающих на Графике 3 (отсортированы от отстающих к лучшим).",
        )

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

    # 4. Вычисление: процент выполнения плана
    if ("процент" in t or "выполнен" in t or "выполнение" in t) and any(w in t for w in ("добавь", "колонк", "столбец", "посчитай", "рассчитай", "вычисли", "%")):
        return m.Plan(
            commands=[
                m.AddCalcColumn(
                    cmd="ADD_CALC_COLUMN",
                    name="execution_pct",
                    label="Выполнение плана, %",
                    fmt="percent",
                    formula={
                        "op": "mul",
                        "args": [
                            {
                                "op": "div",
                                "args": [
                                    {"op": "col", "name": "fact_amount"},
                                    {"op": "col", "name": "plan_amount"},
                                ],
                            },
                            {"op": "const", "value": 100},
                        ],
                    },
                )
            ],
            reply="Добавил колонку «Выполнение плана, %» в единую таблицу.",
        )

    # NEW-03: Sort TOP by execution percentage and rebind Chart 3
    if ("процент" in t or "выполнен" in t) and ("топ" in t or "сортируй" in t or "перестрой" in t or "третий" in t or "3" in t or "гистограмм" in t):
        target_col = "execution_pct" if any(c.name == "execution_pct" for c in (state.ws.calc if state.ws else [])) else "exec_pct"
        return m.Plan(
            commands=[
                m.BindChartSpec(
                    cmd="BIND_CHART_SPEC",
                    slot=3,
                    title="ТОП по выполнению плана (%)",
                    sort_by=target_col,
                    sort_dir="desc",
                    top_n=10,
                    metrics=[target_col],
                )
            ],
            reply="Перестроил 3-й график: гистограмма ТОП-10 с сортировкой по проценту выполнения плана.",
        )

    m_export = re.match(r"^(скачай|экспорт|выгрузи)( в| формат)?\s*(html|csv|xlsx|excel)", t)
    if m_export:
        fmt = "xlsx" if "excel" in m_export.group(3) else m_export.group(3)
        return m.Plan(
            commands=[m.Export(cmd="EXPORT", format=fmt)],
            reply=f"Подготавливаю файл для скачивания в формате {fmt.upper()}...",
        )

    # Heatmap toggle for 4th chart
    if "теплова" in t or "матриц" in t or "хитмап" in t or "heatmap" in t:
        return m.Plan(
            commands=[
                m.BindChartSpec(
                    cmd="BIND_CHART_SPEC",
                    slot=4,
                    chart_type="heatmap",
                    title="Тепловая карта выполнения плана (Регионы × Месяцы)",
                )
            ],
            reply="Перестроил 4-й график в режим тепловой матрицы (Heatmap) по регионам и месяцам.",
        )

    if ("линейн" in t or "линию" in t or "тренд" in t) and ("4" in t or "четверт" in t or "график" in t or "динамик" in t):
        return m.Plan(
            commands=[
                m.BindChartSpec(
                    cmd="BIND_CHART_SPEC",
                    slot=4,
                    chart_type="line",
                    title="Динамика выполнения плана",
                )
            ],
            reply="Перестроил 4-й график в режим линейного тренда с отсечкой 100%.",
        )

    # Switch structure chart 2 period: all time vs last period
    if "структур" in t and ("весь период" in t or "все врем" in t or "не за последн" in t or "за все" in t or "за весь" in t):
        return m.Plan(
            commands=[
                m.BindChartSpec(
                    cmd="BIND_CHART_SPEC",
                    slot=2,
                    title="Структура продаж за весь период",
                    last_period=False,
                )
            ],
            reply="Перестроил 2-й график (структура продаж): теперь доли рассчитываются суммарно за весь доступный период, а не только за последний месяц.",
        )

    if "структур" in t and ("последн" in t or "актуальн" in t) and ("не за" not in t):
        return m.Plan(
            commands=[
                m.BindChartSpec(
                    cmd="BIND_CHART_SPEC",
                    slot=2,
                    title="Структура продаж за последний период",
                    last_period=True,
                )
            ],
            reply="Перестроил 2-й график (структура продаж): теперь отображаются доли только за последний актуальный период.",
        )

    # Remove KPI card
    m_kpi = re.search(r"^(?:убери|удали|скрой)\s+(?:плашку|карточку|кпи|kpi|показатель)\s+(.+)$", t)
    if m_kpi:
        raw_target = m_kpi.group(1).strip()
        clean_target = re.sub(r"[+-]?\d+(?:[\.,]\d+)?\s*%?", "", raw_target).strip("«»\"' ").strip()
        return m.Plan(
            commands=[m.RemoveKpiCard(cmd="REMOVE_KPI_CARD", label=clean_target or raw_target)],
            reply=f"Убрал плашку «{clean_target or raw_target}» с дашборда.",
        )

    # Remove chart by slot number or name
    m_chart = re.search(r"^(?:убери|удали|скрой|закрой)\s+(?:(\d)-?[йи]?\s+график|график\s*(\d)|(\d)\s+график)", t)
    if m_chart:
        digits = [g for g in m_chart.groups() if g and g.isdigit()]
        if digits:
            slot = int(digits[0])
            return m.Plan(
                commands=[m.RemoveChart(cmd="REMOVE_CHART", slot=slot)],
                reply=f"Убрал график {slot} с дашборда.",
            )

    slot_words = {"первый": 1, "второй": 2, "третий": 3, "четвертый": 4, "четвёртый": 4}
    for word, sl in slot_words.items():
        if word in t and ("график" in t or "чарт" in t) and any(w in t for w in ("убери", "удали", "скрой", "закрой")):
            return m.Plan(
                commands=[m.RemoveChart(cmd="REMOVE_CHART", slot=sl)],
                reply=f"Убрал график {sl} с дашборда.",
            )

    return None
