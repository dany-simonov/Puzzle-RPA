import re

from backend.dsl import models as m
from backend.engine import presets
from backend.engine.session import State


def compile_mock(user_text: str, state: State) -> m.Plan:
    t = user_text.strip().lower()

    # 0. Удаление/скрытие плашек, колонок и графиков
    # Remove calc column (BUG-05) - must precede general deletes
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

    # 0. Slot Filling responses (NEW-08)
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

    # Search dashboard by keyword (NEW-06)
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
        m_cp = re.search(r"(?:копи[юя]|дубликат|склонируй)(?:\s+дашборда?)?(?:\s+(?:с\s+названием|как|в))?\s*[«\"']?([^«\"']+)?[»\"']?$", user_text.strip(), re.IGNORECASE)
        new_name = None
        if m_cp and m_cp.group(1):
            cl = m_cp.group(1).strip("«»\"' ").strip()
            if cl.lower() not in ("дашборда", "дашборд", "текущего", "отчета"):
                new_name = cl
        return m.Plan(
            commands=[m.CopyDashboard(cmd="COPY_DASHBOARD", new_name=new_name)],
            reply=f"Создал копию дашборда{' «' + new_name + '»' if new_name else ''}.",
        )

    # Rename dashboard (NEW-04)
    m_ren = re.search(r"переименуй(?:\s+дашборд)?(?:\s+(?:в|на))?\s*[«\"']?([^«\"']+)?[»\"']?$", user_text.strip(), re.IGNORECASE)
    if m_ren and m_ren.group(1):
        new_name = m_ren.group(1).strip("«»\"' ").strip()
        return m.Plan(
            commands=[m.RenameDashboard(cmd="RENAME_DASHBOARD", new_name=new_name)],
            reply=f"Переименовал дашборд в «{new_name}».",
        )

    # Save dashboard command
    m_save = re.match(r"^сохрани( дашборд)?( как| под названием)?\s*[«\"']?([^«\"']+)?[»\"']?$", user_text.strip(), re.IGNORECASE)
    if m_save and "мои" not in t and "список" not in t:
        name = m_save.group(3)
        return m.Plan(
            commands=[m.SaveDashboard(cmd="SAVE_DASHBOARD", name=name.strip() if name else None)],
            reply=f"Дашборд сохранён{' под названием «' + name.strip() + '»' if name else ''}.",
        )

    # List dashboards (BUG-01) - explicit match
    if re.search(r"\b(?:покажи|список|мои|открой\s+каталог)\b.*\bдашборд", t) and not any(w in t for w in ("копи", "сделай", "дубликат", "переименуй", "удали", "найди", "поиск")):
        return m.Plan(
            commands=[m.ListDashboards(cmd="LIST_DASHBOARDS")],
            reply="Вот список ваших сохранённых дашбордов:",
        )

    # Share of total (BUG-02) - must precede region filter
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

    m_kpi = re.search(r"(убери|удали|скрой)\s+(плашку|карточку|кпи|kpi)\s+(.+)", t)
    if m_kpi:
        target = m_kpi.group(3).strip()
        return m.Plan(
            commands=[m.RemoveKpiCard(cmd="REMOVE_KPI_CARD", label=target)],
            reply=f"Убрал плашку «{target}» с дашборда.",
        )
    m_chart = re.search(r"(убери|удали|скрой)\s+(?:(\d)-?[йи]?\s+график|график\s+(\d)|(\d)\s+график)", t)
    if m_chart:
        slot = int(m_chart.group(2) or m_chart.group(3) or m_chart.group(4) or 1)
        return m.Plan(
            commands=[m.RemoveChart(cmd="REMOVE_CHART", slot=slot)],
            reply=f"Убрал график {slot} с дашборда.",
        )

    # 1. Запрос на план-факт дашборд
    if "план" in t and "факт" in t or "продаж" in t and ("собери" in t or "покажи" in t or "дашборд" in t):
        period_kind = "last_year"
        period_n = 12
        year_num = None

        m_yr = re.search(r"(\b20\d{2}\b)\s*г(?:од)?", t) or re.search(r"за\s*(\b20\d{2}\b)", t)
        if m_yr:
            period_kind = "year"
            year_num = int(m_yr.group(1))

        m_ny = re.search(r"(?:за\s+)?(?:последние\s+)?(\d+)\s*(?:год|года|лет)", t)
        if m_ny and not m_yr:
            period_kind = "last_n_months"
            period_n = int(m_ny.group(1)) * 12
        elif "квартал" in t:
            period_kind = "last_quarter"
        elif "месяц" in t:
            period_kind = "last_month"

        dims = ["period", "region"]
        if "точк" in t or "магазин" in t or "outlet" in t:
            dims.append("outlet")
        if "продукт" in t or "товар" in t:
            dims.append("product")
        if "клиент" in t or "контрагент" in t:
            dims.append("client")
        if "договор" in t or "контракт" in t:
            dims.append("contract")
        if len(dims) == 2:
            dims.append("outlet")

        cmds = [
            m.FetchBaseTable(
                cmd="FETCH_BASE_TABLE",
                dims=dims,
                measures=["plan_amount", "fact_amount"],
                period=m.PeriodSpec(kind=period_kind, year=year_num, n=period_n),
            ),
            m.BuildDashboard(cmd="BUILD_DASHBOARD", title=f"План-факт продаж за {year_num} год" if year_num else "План-факт продаж"),
        ]
        return m.Plan(
            commands=cmds,
            reply=f"Выгрузил данные за {year_num} год и построил дашборд." if year_num else "Выгрузил данные и построил дашборд план-факта продаж.",
            summary_template="План за выбранный период {{exec_verb}} на {{kpi_exec_pct}}%: факт {{kpi_fact}} при плане {{kpi_plan}} (отклонение {{kpi_diff_abs}}). Лидер по продажам — {{top_name}} ({{top_value}}). Динамика к прошлому периоду: {{dynamics_word}} {{kpi_dynamics_pct}}.",
        )

    # 2. Запрос по скидкам (BUG-07)
    if "скидк" in t and ("покажи" in t or "собери" in t or "дашборд" in t or "клиент" in t):
        period_kind = "last_year"
        period_n = 12
        year_num = None

        m_yr = re.search(r"(\b20\d{2}\b)\s*г(?:од)?", t) or re.search(r"за\s*(\b20\d{2}\b)", t)
        if m_yr:
            period_kind = "year"
            year_num = int(m_yr.group(1))

        m_ny = re.search(r"(?:за\s+)?(?:последние\s+)?(\d+)\s*(?:год|года|лет)", t)
        if m_ny and not m_yr:
            period_kind = "last_n_months"
            period_n = int(m_ny.group(1)) * 12
        elif "квартал" in t:
            period_kind = "last_quarter"

        dims = ["period", "region", "client", "reason", "outlet", "product", "contract"]
        cmds = [
            m.FetchBaseTable(
                cmd="FETCH_BASE_TABLE",
                dims=dims,
                measures=["fact_amount", "discount_amount"],
                period=m.PeriodSpec(kind=period_kind, year=year_num, n=period_n),
            ),
            m.BuildDashboard(cmd="BUILD_DASHBOARD", title=f"Анализ скидок за последние {period_n // 12} года" if (period_kind == "last_n_months" and period_n >= 24) else "Анализ скидок", preset="discounts"),
        ]
        return m.Plan(
            commands=cmds,
            reply=f"Выгрузил журнал скидок за последние {period_n // 12} года и построил аналитический дашборд." if (period_kind == "last_n_months" and period_n >= 24) else "Выгрузил журнал скидок и построил аналитический дашборд.",
            summary_template="За период предоставлено скидок на {{kpi_discount}}. Больше всего скидок — {{top_discount_name}} ({{top_discount_value}}).",
        )

    # 2.4 Тепловая матрица / Heatmap для 4-го графика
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

    # 2.45 Сравни продажи по торговым точкам, выдели отстающих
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

    # 2.5 Переключение периода для структуры продаж (Donut)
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

    # 3. Перестройка графиков (проверяем ДО добавления колонок)
    if "перестрой" in t or "график" in t and ("сортируй" in t or "покажи" in t or "измени" in t):
        if "третий" in t or "3" in t or "топ" in t or "гистограмм" in t:
            target_col = "execution_pct" if any(c.name == "execution_pct" for c in (state.ws.calc if state.ws else [])) else "fact_amount"
            return m.Plan(
                commands=[
                    m.BindChartSpec(
                        cmd="BIND_CHART_SPEC",
                        slot=3,
                        title="ТОП по выполнению плана (%)" if target_col == "execution_pct" else "ТОП по объёму продаж",
                        sort_by=target_col,
                        sort_dir="desc",
                        metrics=[target_col],
                    )
                ],
                reply=f"Перестроил 3-й график: гистограмма ТОП с сортировкой по колонке «{target_col}».",
            )
        if "четверт" in t or "4" in t or "динамик" in t:
            target_col = "fact_mom_pct" if any(c.name == "fact_mom_pct" for c in (state.ws.calc if state.ws else [])) else "exec_pct"
            return m.Plan(
                commands=[
                    m.BindChartSpec(
                        cmd="BIND_CHART_SPEC",
                        slot=4,
                        title="Динамика показателей во времени",
                        metrics=[target_col],
                    )
                ],
                reply=f"Перестроил 4-й график с учётом динамики «{target_col}».",
            )

    # 4. Вычисление: процент выполнения
    if "процент" in t and "выполнен" in t or "выполнение" in t:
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

    # 4. Вычисление: отклонение
    if "отклонен" in t:
        return m.Plan(
            commands=[
                m.AddCalcColumn(
                    cmd="ADD_CALC_COLUMN",
                    name="diff_abs",
                    label="Отклонение, ₽",
                    fmt="money",
                    formula={
                        "op": "sub",
                        "args": [
                            {"op": "col", "name": "fact_amount"},
                            {"op": "col", "name": "plan_amount"},
                        ],
                    },
                )
            ],
            reply="Добавил колонку «Отклонение, ₽» в таблицу.",
        )

    # 5. Вычисление: динамика к прошлому месяцу (MoM)
    if "динамик" in t and ("месяц" in t or "мом" in t or "пред" in t):
        return m.Plan(
            commands=[
                m.AddCalcColumn(
                    cmd="ADD_CALC_COLUMN",
                    name="fact_mom_pct",
                    label="Динамика к прошлому месяцу, %",
                    fmt="percent",
                    formula={"op": "pct_change", "arg": {"op": "col", "name": "fact_amount"}},
                )
            ],
            reply="Рассчитал динамику факт продаж месяц к месяцу (MoM, %).",
        )

    # 5.5 Сброс фильтров
    if "сброс" in t or "очист" in t or "убери фильтр" in t or "все регион" in t or "снять фильтр" in t:
        clear = ["*"] if ("все" in t or "фильтр" in t) else ["region"]
        return m.Plan(
            commands=[m.ConfigureControls(cmd="CONFIGURE_CONTROLS", clear_filters=clear)],
            reply="Сбросил активные фильтры дашборда.",
        )

    # 6. Фильтр по региону
    region_map = {
        "дальн": "Дальневосточный",
        "дфо": "Дальневосточный",
        "приволж": "Приволжский",
        "пфо": "Приволжский",
        "северо-запад": "Северо-Западный",
        "сзфо": "Северо-Западный",
        "северо-кавказ": "Северо-Кавказский",
        "скфо": "Северо-Кавказский",
        "сибир": "Сибирский",
        "сфо": "Сибирский",
        "урал": "Уральский",
        "уфо": "Уральский",
        "центральн": "Центральный",
        "цфо": "Центральный",
        "южн": "Южный",
        "юфо": "Южный",
    }
    found_reg = None
    for k_reg, v_reg in region_map.items():
        if k_reg in t:
            found_reg = v_reg
            break

    if found_reg or ("регион" in t and "разрез" not in t):
        reg = found_reg or "Центральный"
        return m.Plan(
            commands=[
                m.ConfigureControls(
                    cmd="CONFIGURE_CONTROLS",
                    filters={"region": [reg]},
                )
            ],
            reply=f"Отфильтровал дашборд: выбран регион «{reg}». Все графики и KPI пересчитаны.",
        )

    # 9. Переключение разреза
    if "разрез" in t or "срез" in t or "точки" in t or "точкам" in t or "продуктам" in t or "товарам" in t or "договор" in t or "контракт" in t or "клиент" in t:
        if "договор" in t or "контракт" in t:
            sl = "contract"
        elif "продукт" in t or "товар" in t:
            sl = "product"
        elif "точк" in t or "магазин" in t:
            sl = "outlet"
        elif "клиент" in t or "контрагент" in t:
            sl = "client"
        else:
            sl = "region"
        return m.Plan(
            commands=[m.ConfigureControls(cmd="CONFIGURE_CONTROLS", slice=sl)],
            reply=f"Переключил срез дашборда на «{sl}».",
        )

    # 10. Переименование
    m_ren = re.search(r"переименуй( дашборд)?( в| на)?\s*[«\"']?([^«\"']+)?[»\"']?$", t)
    if m_ren and m_ren.group(3):
        new_name = m_ren.group(3).strip()
        return m.Plan(
            commands=[m.RenameDashboard(cmd="RENAME_DASHBOARD", new_name=new_name)],
            reply=f"Переименовал дашборд в «{new_name}».",
        )

    # 11. Удаление дашборда
    m_del = re.search(r"удали( дашборд)?\s*[«\"']?([^«\"']+)?[»\"']?$", t)
    if m_del and m_del.group(2) and not any(w in t for w in ("таблиц", "баз", "график", "плашк", "колонк", "столбец", "расчет", "вычислени")):
        name = m_del.group(2).strip()
        return m.Plan(
            commands=[m.DeleteDashboard(cmd="DELETE_DASHBOARD", name=name)],
            reply=f"Удаляю дашборд «{name}»...",
        )

    # 12. Удаление плашки / KPI
    m_kpi = re.search(r"^(?:убери|удали|скрой)\s+(?:плашку|карточку|кпи|kpi|показатель)\s+(.+)$", t)
    if m_kpi:
        raw_target = m_kpi.group(1).strip()
        clean_target = re.sub(r"[+-]?\d+(?:[\.,]\d+)?\s*%?", "", raw_target).strip("«»\"' ").strip()
        return m.Plan(
            commands=[m.RemoveKpiCard(cmd="REMOVE_KPI_CARD", label=clean_target or raw_target)],
            reply=f"Убрал плашку «{clean_target or raw_target}» с дашборда.",
        )

    # 13. Удаление графика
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

    # 14. Поиск дашборда
    m_find = re.search(r"найди( дашборд)?\s*(про|по)?\s*[«\"']?([^«\"']+)?[»\"']?$", t)
    if m_find and m_find.group(3):
        q = m_find.group(3).strip()
        return m.Plan(
            commands=[m.ListDashboards(cmd="LIST_DASHBOARDS", query=q)],
            reply=f"Ищу дашборды по запросу «{q}»...",
        )

    # Default fallback: clarify
    return m.Plan(
        commands=[
            m.ClarifyIntent(
                cmd="CLARIFY_INTENT",
                question="Уточните, пожалуйста, какую аналитическую задачу нужно решить?",
                options=[
                    "План-факт продаж по регионам",
                    "Анализ скидок и клиентов",
                    "Динамика за последний квартал",
                    "Показать мои дашборды",
                ],
            )
        ],
        reply="Не до конца понял задачу, выберите один из вариантов ниже:",
    )
