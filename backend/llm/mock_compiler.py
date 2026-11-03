import re

from backend.dsl import models as m
from backend.engine import presets
from backend.engine.session import State


def compile_mock(user_text: str, state: State) -> m.Plan:
    t = user_text.strip().lower()

    # 0. Удаление/скрытие плашек и графиков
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
        if "квартал" in t:
            period_kind = "last_quarter"
        elif "месяц" in t:
            period_kind = "last_month"

        dims = ["period", "region", "outlet", "product", "contract"]
        if "клиент" in t:
            dims.append("client")

        cmds = [
            m.FetchBaseTable(
                cmd="FETCH_BASE_TABLE",
                dims=dims,
                measures=["plan_amount", "fact_amount"],
                period=m.PeriodSpec(kind=period_kind),
            ),
            m.BuildDashboard(cmd="BUILD_DASHBOARD", title="План-факт продаж"),
        ]
        return m.Plan(
            commands=cmds,
            reply="Выгрузил данные и построил дашборд план-факта продаж.",
            summary_template="План за выбранный период {{exec_verb}} на {{kpi_exec_pct}}%: факт {{kpi_fact}} при плане {{kpi_plan}} (отклонение {{kpi_diff_abs}}). Лидер по продажам — {{top_name}} ({{top_value}}). Динамика к прошлому периоду: {{dynamics_word}} {{kpi_dynamics_pct}}.",
        )

    # 2. Запрос по скидкам
    if "скидк" in t and ("покажи" in t or "собери" in t or "дашборд" in t or "клиент" in t):
        cmds = [
            m.FetchBaseTable(
                cmd="FETCH_BASE_TABLE",
                dims=["period", "region", "client", "reason"],
                measures=["fact_amount", "discount_amount"],
                period=m.PeriodSpec(kind="last_year"),
            ),
            m.BuildDashboard(cmd="BUILD_DASHBOARD", title="Анализ скидок", preset="discounts"),
        ]
        return m.Plan(
            commands=cmds,
            reply="Выгрузил журнал скидок и построил аналитический дашборд.",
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

    # 3. Перестройка графиков (проверяем ДО добавления колонок)
    if "перестрой" in t or "график" in t and ("сортируй" in t or "покажи" in t or "измени" in t):
        if "третий" in t or "3" in t or "топ" in t or "гистограмм" in t:
            target_col = "execution_pct" if any(c.name == "execution_pct" for c in (state.ws.calc if state.ws else [])) else "fact_amount"
            return m.Plan(
                commands=[
                    m.BindChartSpec(
                        cmd="BIND_CHART_SPEC",
                        slot=3,
                        title="ТОП по выполнению плана",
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
    if m_del and m_del.group(2) and "таблиц" not in t and "баз" not in t and "график" not in t and "плашк" not in t:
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
