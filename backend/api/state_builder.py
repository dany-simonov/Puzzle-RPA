from datetime import date
from typing import Any

import polars as pl

from backend.data.source import DataSource
from backend.engine import builtins, formulas, presets, stats
from backend.engine.registry import DIMS, MEASURES
from backend.engine.session import State
from backend.engine.workspace import Workspace


def build_ui_state(state: State, source: DataSource) -> dict[str, Any]:
    ws = state.ws
    if not ws:
        return {
            "has_data": False,
            "has_dashboard": False,
            "title": "",
            "query": state.query,
            "kpis": [],
            "charts": [],
            "controls": {},
            "filter_options": {},
            "table_preview": None,
            "narrative": None,
            "history": [],
            "dashboard_id": None,
        }

    # Filtered dataframe
    filters = state.controls.get("filters", {})
    df_filtered = stats.apply_filters(ws.frame(), filters)

    # 1. KPI Cards
    kpis = stats.kpi_snapshot(ws, list(state.kpis), state.controls, state.fetch)

    # 2. Filter Options with Cascades
    # If region filter is applied, outlets are restricted to those regions
    filter_options = {}
    base_frame = ws.base
    for dim in ws.dims:
        if dim == "period":
            unique_vals = sorted(base_frame["period"].unique().to_list())
            filter_options["period"] = [d.isoformat() for d in unique_vals]
        elif dim == "outlet" and "region" in filters and filters["region"]:
            # Cascade: outlet restricted to selected regions
            sub_outlets = base_frame.filter(pl.col("region").is_in(filters["region"]))["outlet"].unique().to_list()
            filter_options["outlet"] = sorted(sub_outlets)
        else:
            filter_options[dim] = sorted(base_frame[dim].unique().to_list())

    # 3. Chart Data (Pre-aggregated for instant client rendering)
    chart_payloads = []
    slice_dim = state.controls.get("slice") or presets.default_slice(state.preset or "plan_fact", list(ws.dims))
    
    for c in state.charts:
        slot = c.get("slot")
        ctype = c.get("type", "bar")
        title = c.get("title", f"График {slot}")
        raw_dim = c.get("dim")
        dim = slice_dim if raw_dim == "$slice" else raw_dim
        metrics = c.get("metrics") or ["fact_amount"]
        top_n = c.get("top_n")
        sort_by = c.get("sort_by")
        sort_dir = c.get("sort_dir", "desc")

        if not dim or dim not in df_filtered.columns:
            dim = "period" if "period" in df_filtered.columns else df_filtered.columns[0]

        granularity = state.controls.get("granularity", "month")
        target_df = df_filtered
        group_col = dim

        # Adjust time dimension according to granularity switcher
        if dim == "period":
            if granularity == "quarter":
                group_col = "quarter_label"
                target_df = target_df.with_columns(
                    pl.concat_str([
                        pl.col("period").dt.year().cast(pl.Utf8),
                        pl.lit("-Q"),
                        pl.col("period").dt.quarter().cast(pl.Utf8)
                    ]).alias(group_col)
                )
            elif granularity == "year":
                group_col = "year_label"
                target_df = target_df.with_columns(
                    pl.col("period").dt.year().cast(pl.Utf8).alias(group_col)
                )

        # Aggregate for this chart
        try:
            agg_sums = [pl.col(m).sum().alias(m) for m in ws.measures if m in target_df.columns]
            chart_df = target_df.group_by(group_col, maintain_order=True).agg(agg_sums)
            # Add calc columns
            for calc_col in ws.calc:
                chart_df = formulas.compute_column(chart_df, [group_col], calc_col.name, calc_col.formula, ws.step_months)
            
            # Sort
            if sort_by and sort_by in chart_df.columns:
                chart_df = chart_df.sort(sort_by, descending=(sort_dir == "desc"))
            elif group_col in ("period", "quarter_label", "year_label"):
                chart_df = chart_df.sort(group_col)
            
            if top_n:
                chart_df = chart_df.head(top_n)

            # Convert to series dict
            labels = [v.isoformat() if isinstance(v, date) else str(v) for v in chart_df[group_col].to_list()]
            series_data = {}
            for m in metrics:
                if m in chart_df.columns:
                    series_data[m] = [None if v is None else round(float(v), 2) for v in chart_df[m].to_list()]

            # Adjust title for granularity if relevant
            chart_title = title
            if dim == "period":
                if granularity == "quarter":
                    chart_title = chart_title.replace("по периодам", "по кварталам").replace("по месяцам", "по кварталам")
                elif granularity == "year":
                    chart_title = chart_title.replace("по периодам", "по годам").replace("по месяцам", "по годам")

            chart_payloads.append({
                "slot": slot,
                "type": ctype,
                "title": chart_title,
                "dim": dim,
                "dim_label": DIMS[dim].label if dim in DIMS else dim,
                "labels": labels,
                "series": series_data,
                "metrics_meta": [{
                    "name": m,
                    "label": ws.label(m),
                    "fmt": ws.calc_map()[m].fmt if m in ws.calc_map() else ("money" if "amount" in m else "number")
                } for m in metrics if m in chart_df.columns],
                "top_n": top_n,
                "threshold": c.get("threshold"),
            })
        except Exception as e:
            chart_payloads.append({
                "slot": slot,
                "type": "empty",
                "title": title,
                "error": str(e),
                "labels": [],
                "series": {},
            })

    # 4. Table Preview (first 25 rows)
    table_preview = None
    if df_filtered.height > 0:
        head = df_filtered.head(25)
        cols = ws.schema()
        rows = []
        for r in head.iter_rows(named=True):
            rows.append({k: (v.isoformat() if isinstance(v, date) else v) for k, v in r.items()})
        table_preview = {
            "columns": cols,
            "rows": rows,
            "total_rows": df_filtered.height,
            "total_unfiltered": ws.base.height,
        }

    # 5. Narrative Summary Hydration
    narrative_text = None
    if state.summary_template:
        var_values = stats.compute_vars(
            ws.base,
            list(ws.measures),
            list(ws.dims),
            state.controls,
            state.fetch.get("period_label", "выбранный период"),
            {d: DIMS[d].label for d in ws.dims if d in DIMS},
        )
        narrative_text = stats.hydrate(state.summary_template, var_values)

    return {
        "has_data": True,
        "has_dashboard": state.has_dashboard,
        "title": state.title or "Дашборд",
        "query": state.query,
        "dashboard_id": state.dashboard_id,
        "period_label": state.fetch.get("period_label", ""),
        "preset": state.preset,
        "kpis": kpis,
        "charts": chart_payloads,
        "controls": state.controls,
        "slice_options": [{"key": d, "label": DIMS[d].label} for d in presets.slice_options(list(ws.dims))],
        "filter_options": filter_options,
        "table_preview": table_preview,
        "narrative": narrative_text,
    }
