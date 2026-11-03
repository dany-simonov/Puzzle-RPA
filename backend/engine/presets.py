from backend.engine import builtins
from backend.engine.registry import DIMS, MEASURES

SLICE_ORDER = ["region", "outlet", "product", "category", "client", "segment", "contract", "contract_status", "reason", "city", "outlet_type"]


def slice_options(dims) -> list[str]:
    ordered = [d for d in SLICE_ORDER if d in dims]
    extras = [d for d in dims if d != "period" and d not in SLICE_ORDER]
    return ordered + extras


def choose_preset(measures) -> str:
    ms = set(measures)
    if {"plan_amount", "fact_amount"} <= ms:
        return "plan_fact"
    if "discount_amount" in ms and "plan_amount" not in ms:
        return "discounts"
    return "sales"


def _chart(slot, ctype, title, dim, metrics, **kw):
    c = {
        "slot": slot, "type": ctype, "title": title, "dim": dim, "series": None, "metrics": metrics,
        "sort_by": None, "sort_dir": "desc", "top_n": None, "follow_metric": True,
    }
    c.update(kw)
    return c


def build_charts(preset: str, dims, measures) -> list[dict]:
    has_period = "period" in dims
    first_dim = "period" if has_period else (slice_options(dims) or [None])[0]
    if preset == "plan_fact":
        return [
            _chart(1, "grouped_bar", "План-факт по периодам", first_dim, ["plan_amount", "fact_amount"]),
            _chart(2, "donut", "Структура продаж за последний период", "$slice", ["fact_amount"], other_threshold=2.5, last_period=True),
            _chart(3, "hbar", "ТОП по объёму продаж", "$slice", ["fact_amount"], top_n=10, sort_by="fact_amount", color_status=True),
            _chart(4, "line", "Динамика выполнения плана", first_dim, ["exec_pct"], threshold=100),
        ]
    if preset == "discounts":
        by_reason = "reason" in dims
        return [
            _chart(1, "bar", "Скидки по периодам", first_dim, ["discount_amount"]),
            _chart(2, "donut", "Структура скидок", "reason" if by_reason else "$slice", ["discount_amount"], other_threshold=2.5, last_period=False),
            _chart(3, "hbar", "ТОП по сумме скидок", "$slice", ["discount_amount"], top_n=10, sort_by="discount_amount"),
            _chart(4, "line", "Доля скидок в продажах, %" if "disc_pct" in builtins.available(measures) else "Количество скидок",
                   first_dim, ["disc_pct"] if "disc_pct" in builtins.available(measures) else ["discount_cnt"]),
        ]
    main = "fact_amount" if "fact_amount" in measures else measures[0]
    trend = "avg_check" if "avg_check" in builtins.available(measures) else ("quantity" if "quantity" in measures else main)
    return [
        _chart(1, "bar", "Продажи по периодам", first_dim, [main]),
        _chart(2, "donut", "Структура продаж за последний период", "$slice", [main], other_threshold=2.5, last_period=True),
        _chart(3, "hbar", "ТОП по объёму продаж", "$slice", [main], top_n=10, sort_by=main),
        _chart(4, "line", "Динамика показателя", first_dim, [trend]),
    ]


def build_kpis(preset: str, dims, measures) -> list[dict]:
    avail = builtins.available(measures)
    k = []

    def card(id_, label, metric, **kw):
        k.append({"id": id_, "label": label, "metric": metric, **kw})

    if preset == "plan_fact":
        card("kpi_plan", "Общий план", "plan_amount", fmt="money", status=None)
        card("kpi_fact", "Общий факт", "fact_amount", fmt="money", status=None)
        card("kpi_exec", "Выполнение плана", "exec_pct", fmt="percent", status="threshold")
        card("kpi_diff", "Отклонение от плана", "diff_abs", fmt="money", status="sign", sub="diff_pct")
    elif preset == "discounts":
        card("kpi_fact", "Общий факт", "fact_amount", fmt="money", status=None) if "fact_amount" in measures else None
        card("kpi_disc", "Сумма скидок", "discount_amount", fmt="money", status=None)
        if "disc_pct" in avail:
            card("kpi_disc_pct", "Скидки к продажам", "disc_pct", fmt="percent", status=None)
        card("kpi_disc_cnt", "Количество скидок", "discount_cnt", fmt="int", status=None) if "discount_cnt" in measures else None
    else:
        for m in measures:
            if m in ("fact_amount", "quantity", "deals_cnt"):
                card(f"kpi_{m}", MEASURES[m].label.replace(", ₽", ""), m, fmt="money" if m == "fact_amount" else "int", status=None)
        if "avg_check" in avail:
            card("kpi_avg", "Средний чек", "avg_check", fmt="money", status=None)
    k = [x for x in k if x]
    if "outlet" in dims and ("fact_amount" in measures or "discount_amount" in measures):
        k.append({"id": "kpi_outlets", "label": "Активные точки", "type": "distinct", "dim": "outlet",
                  "where": "fact_amount" if "fact_amount" in measures else "discount_amount", "fmt": "int", "status": None})
    if "client" in dims and "fact_amount" in measures:
        k.append({"id": "kpi_clients", "label": "Активные клиенты", "type": "distinct", "dim": "client",
                  "where": "fact_amount", "fmt": "int", "status": None})
    base = "fact_amount" if "fact_amount" in measures else (measures[0] if measures else None)
    if base and "period" in dims:
        k.append({"id": "kpi_dyn", "label": "Динамика к прошлому периоду", "type": "dynamics", "metric": base,
                  "fmt": "percent", "status": "growth"})
    return k[:6]


def default_slice(preset: str, dims) -> str | None:
    opts = slice_options(dims)
    if preset == "sales" and "product" in opts:
        return "product"
    if preset == "discounts" and "client" in opts:
        return "client"
    return opts[0] if opts else None


def default_controls(preset: str, dims, measures) -> dict:
    return {
        "filters": {},
        "slice": default_slice(preset, dims),
        "metric": None,
        "granularity": "month",
        "view": "abs",
    }


def default_title(preset: str) -> str:
    return {"plan_fact": "План-факт продаж", "discounts": "Анализ скидок"}.get(preset, "Анализ продаж")
