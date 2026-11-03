import re
from datetime import date

import polars as pl

from backend.engine import builtins, formulas
from backend.engine.registry import DIMS, MEASURES

VARS = {
    "period_label", "slice_label", "kpi_plan", "kpi_fact", "kpi_exec_pct", "kpi_diff_abs", "kpi_diff_pct",
    "kpi_dynamics_pct", "exec_verb", "dynamics_word", "top_name", "top_value", "top_exec_pct", "bottom_name",
    "bottom_value", "bottom_exec_pct", "worst_diff_name", "worst_diff_abs", "active_outlets", "active_clients",
    "kpi_discount", "kpi_disc_pct", "top_discount_name", "top_discount_value", "rows_count",
}

DEFAULT_TEMPLATES = {
    "plan_fact": (
        "План за период «{{period_label}}» {{exec_verb}} на {{kpi_exec_pct}}%: факт {{kpi_fact}} при плане {{kpi_plan}} "
        "(отклонение {{kpi_diff_abs}}, {{kpi_diff_pct}}). Лидер по объёму — {{top_name}} ({{top_value}}, выполнение {{top_exec_pct}}%), "
        "наибольшее отставание по выполнению — {{bottom_name}} ({{bottom_exec_pct}}%). "
        "Динамика факта к прошлому периоду: {{dynamics_word}} {{kpi_dynamics_pct}}. Активных торговых точек: {{active_outlets}}."
    ),
    "sales": (
        "За период «{{period_label}}» продажи составили {{kpi_fact}}. Лидер по объёму — {{top_name}} ({{top_value}}). "
        "Динамика к прошлому периоду: {{dynamics_word}} {{kpi_dynamics_pct}}."
    ),
    "discounts": (
        "За период «{{period_label}}» предоставлено скидок на {{kpi_discount}}. Больше всего скидок — {{top_discount_name}} ({{top_discount_value}})."
    ),
}


def fmt_money(v) -> str:
    if v is None:
        return "н/д"
    sign = "−" if v < 0 else ""
    return f"{sign}{abs(round(v)):,}".replace(",", "\u00A0") + "\u00A0₽"


def fmt_signed_money(v) -> str:
    if v is None:
        return "н/д"
    return ("+" if v > 0 else "") + fmt_money(v)


def fmt_pct(v, signed=False, digits=1) -> str:
    if v is None:
        return "н/д"
    s = f"{v:.{digits}f}".replace("-", "−")
    return ("+" if signed and v > 0 else "") + s


def apply_filters(df: pl.DataFrame, filters: dict) -> pl.DataFrame:
    for dim, values in (filters or {}).items():
        if not values or dim not in df.columns:
            continue
        if dim == "period":
            vals = [v if isinstance(v, date) else date.fromisoformat(str(v)[:10]) for v in values]
            df = df.filter(pl.col("period").is_in(vals))
        else:
            df = df.filter(pl.col(dim).is_in(values))
    return df


def _aggregate(df: pl.DataFrame, by: list[str], measures: list[str]) -> pl.DataFrame:
    sums = [pl.col(m).sum().alias(m) for m in measures]
    out = df.group_by(by, maintain_order=True).agg(sums) if by else df.select(sums)
    for name, spec in builtins.available(measures).items():
        out = formulas.compute_column(out, by, name, formulas.normalize(spec["formula"]))
    return out


def _shift(d: date, months: int) -> date:
    idx = d.year * 12 + d.month - 1 + months
    return date(idx // 12, idx % 12 + 1, 1)


def dynamics(df: pl.DataFrame, filters: dict, metric: str, measures: list[str]) -> float | None:
    if "period" not in df.columns:
        return None
    no_period = {k: v for k, v in filters.items() if k != "period"}
    base = apply_filters(df, no_period)
    selected = filters.get("period") or []
    if selected:
        months = sorted({date.fromisoformat(v[:10]) for v in selected})
    else:
        months = sorted(base["period"].unique().to_list())
    if not months:
        return None
    prev = [_shift(m, -12) for m in months]
    cur_df = base.filter(pl.col("period").is_in(months))
    prv_df = base.filter(pl.col("period").is_in(prev))
    if prv_df.height == 0 and len(months) > 0:
        n = len(months)
        first = months[0]
        prev = [_shift(first, -(i + 1)) for i in range(n)]
        prv_df = base.filter(pl.col("period").is_in(prev))
    if prv_df.height == 0:
        return None
    cur = _aggregate(cur_df, [], measures)
    prv = _aggregate(prv_df, [], measures)
    c, p = cur[metric][0], prv[metric][0]
    if c is None or p in (None, 0):
        return None
    return (c - p) / p * 100


def compute_vars(df: pl.DataFrame, measures: list[str], dims: list[str], controls: dict, period_label: str, slice_labels: dict) -> dict:
    filters = controls.get("filters", {})
    f = apply_filters(df, filters)
    total = _aggregate(f, [], measures)
    row = total.row(0, named=True) if total.height else {}
    v = {"period_label": period_label, "rows_count": f"{f.height:,}".replace(",", " ")}
    v["kpi_plan"] = fmt_money(row.get("plan_amount"))
    v["kpi_fact"] = fmt_money(row.get("fact_amount"))
    v["kpi_exec_pct"] = fmt_pct(row.get("exec_pct"))
    v["kpi_diff_abs"] = fmt_signed_money(row.get("diff_abs"))
    v["kpi_diff_pct"] = fmt_pct(row.get("diff_pct"), signed=True) + "%" if row.get("diff_pct") is not None else "н/д"
    v["kpi_discount"] = fmt_money(row.get("discount_amount"))
    v["kpi_disc_pct"] = fmt_pct(row.get("disc_pct"))
    ex = row.get("exec_pct")
    v["exec_verb"] = "выполнен" if ex is not None and ex >= 100 else "не выполнен"
    main = "fact_amount" if "fact_amount" in measures else (measures[0] if measures else None)
    dyn = dynamics(df, filters, main, measures) if main else None
    v["kpi_dynamics_pct"] = (fmt_pct(dyn, signed=False) + "%") if dyn is not None else "н/д"
    v["dynamics_word"] = "рост" if dyn is not None and dyn >= 0 else ("снижение" if dyn is not None else "изменение")
    sl = controls.get("slice")
    v["slice_label"] = slice_labels.get(sl, "") if sl else ""
    if sl and sl in f.columns and f.height:
        g = _aggregate(f, [sl], measures)
        if main:
            top = g.sort(main, descending=True).row(0, named=True)
            v["top_name"], v["top_value"] = top[sl], fmt_money(top[main])
            v["top_exec_pct"] = fmt_pct(top.get("exec_pct"))
        if "exec_pct" in g.columns:
            cand = g.filter(pl.col("exec_pct").is_not_null()).sort("exec_pct")
            if cand.height:
                b = cand.row(0, named=True)
                v["bottom_name"], v["bottom_exec_pct"] = b[sl], fmt_pct(b["exec_pct"])
                v["bottom_value"] = fmt_money(b.get(main))
        if "diff_abs" in g.columns and g.height:
            w = g.sort("diff_abs").row(0, named=True)
            v["worst_diff_name"], v["worst_diff_abs"] = w[sl], fmt_signed_money(w["diff_abs"])
        if "discount_amount" in g.columns:
            t = g.sort("discount_amount", descending=True).row(0, named=True)
            v["top_discount_name"], v["top_discount_value"] = t[sl], fmt_money(t["discount_amount"])
    if "outlet" in f.columns and f.height:
        w = "fact_amount" if "fact_amount" in f.columns else None
        sub = f.filter(pl.col(w) > 0) if w else f
        v["active_outlets"] = str(sub["outlet"].n_unique())
    if "client" in f.columns and f.height:
        sub = f.filter(pl.col("fact_amount") > 0) if "fact_amount" in f.columns else f
        v["active_clients"] = str(sub["client"].n_unique())
    return v


def fmt_value(v, fmt: str) -> str:
    if v is None:
        return "н/д"
    if fmt == "money":
        return fmt_money(v)
    if fmt == "percent":
        return fmt_pct(v) + "%"
    if fmt == "int":
        return f"{round(v):,}".replace(",", " ")
    return f"{v:,.2f}".replace(",", " ")


def kpi_snapshot(ws, kpis: list, controls: dict, fetch: dict) -> list[dict]:
    measures = list(ws.measures)
    f = apply_filters(ws.base, controls.get("filters", {}))
    total = _aggregate(f, [], measures)
    row = total.row(0, named=True) if total.height else {}
    out = []
    for k in kpis:
        kind = k.get("type", "metric")
        if kind == "distinct":
            sub = f.filter(pl.col(k["where"]) > 0) if k.get("where") in f.columns else f
            val = sub[k["dim"]].n_unique() if (sub.height and k.get("dim") in sub.columns) else 0
        elif kind == "dynamics":
            val = dynamics(ws.base, controls.get("filters", {}), k["metric"], measures)
        else:
            val = row.get(k["metric"])
        default_fmt = "int" if kind == "distinct" else "number"
        out.append({"id": k["id"], "label": k["label"], "text": fmt_value(val, k.get("fmt", default_fmt)), "value": val})
    return out


def hydrate(template: str, values: dict) -> str:
    def sub(m):
        return str(values.get(m.group(1), "н/д"))

    return re.sub(r"\{\{\s*([a-z_0-9]+)\s*\}\}", sub, template)


def template_valid(template: str) -> bool:
    names = re.findall(r"\{\{\s*([a-z_0-9]+)\s*\}\}", template)
    return bool(names) and all(n in VARS for n in names) and len(template) < 900 and not re.search(r"\d{4,}", re.sub(r"\{\{.*?\}\}", "", template))
