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

    # 2. Filter Options with Bidirectional Cascades
    filter_options = {}
    base_frame = ws.base
    for dim in ws.dims:
        if dim == "period":
            unique_vals = sorted(base_frame["period"].unique().to_list())
            filter_options["period"] = [d.isoformat() if isinstance(d, date) else str(d) for d in unique_vals]
        else:
            # Bidirectional faceted cascading: filter base_frame by all other active dimension filters
            sub_df = base_frame
            for other_dim, vals in filters.items():
                if other_dim != dim and vals and other_dim in sub_df.columns:
                    if other_dim == "period":
                        try:
                            p_dates = [date.fromisoformat(v[:10]) for v in vals]
                            sub_df = sub_df.filter(pl.col("period").is_in(p_dates))
                        except Exception:
                            pass
                    else:
                        sub_df = sub_df.filter(pl.col(other_dim).is_in(vals))
            unique_items = sorted(sub_df[dim].drop_nulls().unique().to_list())
            filter_options[dim] = unique_items

    # 3. Chart Data (Pre-aggregated for instant client rendering)
    chart_payloads = []
    slice_dim = state.controls.get("slice") or presets.default_slice(state.preset or "plan_fact", list(ws.dims))
    active_metric = state.controls.get("metric")
    active_view = state.controls.get("view", "abs")
    zoom_range = state.controls.get("zoom_range")
    z_from, z_to = None, None
    if zoom_range and len(zoom_range) == 2:
        try:
            z_from = date.fromisoformat(str(zoom_range[0])[:10])
            z_to = date.fromisoformat(str(zoom_range[1])[:10])
        except Exception:
            pass
    
    for c in state.charts:
        slot = c.get("slot")
        ctype = c.get("type", "bar")
        title = c.get("title", f"График {slot}")
        raw_dim = c.get("dim")
        dim = slice_dim if raw_dim == "$slice" else raw_dim
        metrics = list(c.get("metrics") or ["fact_amount"])
        top_n = c.get("top_n")
        sort_by = c.get("sort_by")
        sort_dir = c.get("sort_dir", "desc")

        # Metric Switcher: override metric if selected
        if active_metric and active_metric != "default" and active_metric in ws.known():
            if c.get("follow_metric", True):
                if slot == 4 and c.get("threshold") and any("exec" in m for m in (c.get("metrics") or [])):
                    pass
                else:
                    metrics = [active_metric]
                    if slot == 1:
                        title = f"Динамика ({ws.label(active_metric)})"
                    elif slot == 2:
                        title = f"Структура ({ws.label(active_metric)})"
                    elif slot == 3:
                        title = f"ТОП по показателю «{ws.label(active_metric)}»"
                        sort_by = active_metric

        if not dim or dim not in df_filtered.columns:
            dim = "period" if "period" in df_filtered.columns else df_filtered.columns[0]

        granularity = state.controls.get("granularity", "month")
        target_df = df_filtered
        group_col = dim

        # Synchronous Zoom: if zoom range is active, Charts 2 and 3 re-aggregate over the zoomed range
        if slot in (2, 3) and z_from and z_to and "period" in target_df.columns:
            target_df = target_df.filter((pl.col("period") >= z_from) & (pl.col("period") <= z_to))

        # If chart is scoped to the latest period only (e.g. structure donut by default)
        if c.get("last_period") and "period" in target_df.columns:
            max_period = target_df["period"].max()
            if max_period is not None:
                target_df = target_df.filter(pl.col("period") == max_period)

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

        # Heatmap (e.g. Region x Period matrix)
        if ctype == "heatmap":
            try:
                heat_slice = slice_dim if slice_dim in target_df.columns else ([d for d in ws.dims if d != "period"] or ["region"])[0]
                time_col = "period" if "period" in target_df.columns else ([d for d in ws.dims if d != heat_slice] or ["period"])[0]
                if time_col not in target_df.columns or heat_slice not in target_df.columns:
                    raise ValueError("Heatmap requires at least two dimensions in table")
                heat_dims = [heat_slice, time_col]
                h_sums = [pl.col(m).sum().alias(m) for m in ws.measures if m in target_df.columns]
                h_df = target_df.group_by(heat_dims, maintain_order=True).agg(h_sums)
                for b_name, b_spec in builtins.available(ws.measures).items():
                    if b_name not in h_df.columns:
                        h_df = formulas.compute_column(h_df, heat_dims, b_name, formulas.normalize(b_spec["formula"]), ws.step_months)
                for calc_col in ws.calc:
                    h_df = formulas.compute_column(h_df, heat_dims, calc_col.name, calc_col.formula, ws.step_months)

                target_metric = metrics[0] if metrics and metrics[0] in h_df.columns else ("exec_pct" if "exec_pct" in h_df.columns else "fact_amount")
                x_periods = sorted(h_df[time_col].unique().to_list())
                x_labels = [d.isoformat() if isinstance(d, date) else str(d) for d in x_periods]
                y_slices = sorted(h_df[heat_slice].unique().to_list())

                lookup = {}
                for row in h_df.iter_rows(named=True):
                    p_val = row[time_col].isoformat() if isinstance(row[time_col], date) else str(row[time_col])
                    s_val = str(row[heat_slice])
                    lookup[(s_val, p_val)] = round(float(row[target_metric]), 1) if row.get(target_metric) is not None else None

                z_matrix = []
                for s_val in y_slices:
                    row_vals = [lookup.get((str(s_val), p_val)) for p_val in x_labels]
                    z_matrix.append(row_vals)

                chart_payloads.append({
                    "slot": slot,
                    "type": "heatmap",
                    "title": title or f"Тепловая матрица ({DIMS[heat_slice].label} × Периоды)",
                    "dim": heat_slice,
                    "heatmap_x": x_labels,
                    "heatmap_y": [str(y) for y in y_slices],
                    "heatmap_z": z_matrix,
                    "metric_label": ws.label(target_metric),
                    "metric": target_metric,
                    "labels": x_labels,
                    "series": {},
                })
                continue
            except Exception:
                ctype = "bar"

        # Aggregate for this chart
        try:
            agg_sums = [pl.col(m).sum().alias(m) for m in ws.measures if m in target_df.columns]
            chart_df = target_df.group_by(group_col, maintain_order=True).agg(agg_sums)
            # Built-in metrics (exec_pct, diff_abs, diff_pct, disc_pct, avg_check)
            for b_name, b_spec in builtins.available(ws.measures).items():
                if b_name not in chart_df.columns:
                    chart_df = formulas.compute_column(chart_df, [group_col], b_name, formulas.normalize(b_spec["formula"]), ws.step_months)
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

            # Group small slices into "Прочие" for Donut charts (< 2.5%)
            thresh = c.get("other_threshold", 0)
            if ctype == "donut" and thresh > 0 and metrics and metrics[0] in chart_df.columns and chart_df.height > 2:
                m_main = metrics[0]
                tot = chart_df[m_main].sum()
                if tot and tot > 0:
                    main_df = chart_df.filter((pl.col(m_main) / tot * 100) >= thresh)
                    other_df = chart_df.filter((pl.col(m_main) / tot * 100) < thresh)
                    if other_df.height > 0:
                        other_dict = {group_col: ["Прочие"]}
                        for col in chart_df.columns:
                            if col == group_col:
                                continue
                            if col in ws.measures or (col in chart_df.columns and chart_df[col].dtype.is_numeric()):
                                other_dict[col] = [other_df[col].sum()]
                            else:
                                other_dict[col] = [None]
                        chart_df = pl.concat([main_df, pl.DataFrame(other_dict).select(chart_df.columns)])

            # Convert to series dict
            labels = [v.isoformat() if isinstance(v, date) else str(v) for v in chart_df[group_col].to_list()]
            series_data = {}
            for m in metrics:
                if m in chart_df.columns:
                    series_data[m] = [None if v is None else round(float(v), 2) for v in chart_df[m].to_list()]

            # View Switcher transformations: 'pct' (shares %) and 'dynamics' (change %)
            if active_view == "pct":
                for m in metrics:
                    if m in series_data:
                        tot = sum(abs(v) for v in series_data[m] if v is not None)
                        if tot > 0:
                            series_data[m] = [None if v is None else round((v / tot) * 100, 1) for v in series_data[m]]
            elif active_view == "dynamics" and dim in ("period", "quarter_label", "year_label"):
                for m in metrics:
                    if m in series_data:
                        vals = series_data[m]
                        dyn = [None]
                        for i in range(1, len(vals)):
                            prev, cur = vals[i - 1], vals[i]
                            if prev is not None and cur is not None and prev != 0:
                                dyn.append(round(((cur - prev) / abs(prev)) * 100, 1))
                            else:
                                dyn.append(None)
                        series_data[m] = dyn

            # Adjust title for granularity and view if relevant
            chart_title = title
            if c.get("last_period") is False and "последн" in chart_title.lower():
                chart_title = chart_title.replace("за последний период", "за весь период").replace("за последний актуальный период", "за весь период")
            elif c.get("last_period") is True and "весь период" in chart_title.lower():
                chart_title = chart_title.replace("за весь период", "за последний период")

            if dim == "period":
                if granularity == "quarter":
                    chart_title = chart_title.replace("по периодам", "по кварталам").replace("по месяцам", "по кварталам")
                elif granularity == "year":
                    chart_title = chart_title.replace("по периодам", "по годам").replace("по месяцам", "по годам")

            if active_view == "pct" and "%" not in chart_title:
                chart_title += " (в %)"
            elif active_view == "dynamics" and "динамика" not in chart_title.lower():
                chart_title += " (динамика %)"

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
                    "fmt": ws.calc_map()[m].fmt if m in ws.calc_map() else (builtins.BUILTINS[m]["fmt"] if m in builtins.BUILTINS else ("money" if "amount" in m else "number"))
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

    # 4. Table Preview (expanded up to 500 rows for rich client-side pagination and sorting)
    table_preview = None
    if df_filtered.height > 0:
        head = df_filtered.head(500)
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
    else:
        table_preview = {
            "columns": ws.schema(),
            "rows": [],
            "total_rows": 0,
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

    # 6. Columnar data dictionary for zero-latency client compute (<150KB payload)
    columns_data = {}
    if df_filtered.height > 0:
        if df_filtered.height > 3000:
            grp_dims = [d for d in ("region", "outlet", "product") if d in df_filtered.columns]
            num_cols = [c for c in df_filtered.columns if df_filtered[c].dtype.is_numeric()]
            if grp_dims and num_cols:
                agg_exprs = [pl.col(c).sum().alias(c) for c in num_cols]
                compact_df = df_filtered.group_by(grp_dims, maintain_order=True).agg(agg_exprs)
                if "period" in df_filtered.columns:
                    p_val = df_filtered["period"][0]
                    compact_df = compact_df.with_columns(pl.lit(p_val).alias("period"))
                target_df = compact_df
            else:
                target_df = df_filtered.head(3000)
        else:
            target_df = df_filtered

        for col in target_df.columns:
            s_col = target_df[col]
            if s_col.dtype == pl.Date:
                columns_data[col] = [v.isoformat() if v else None for v in s_col.to_list()]
            elif s_col.dtype.is_numeric():
                columns_data[col] = [round(float(v), 2) if v is not None else None for v in s_col.to_list()]
            else:
                columns_data[col] = [str(v) if v is not None else None for v in s_col.to_list()]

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
        "slice_options": [{"key": d, "label": DIMS[d].label if d in DIMS else d} for d in presets.slice_options(list(ws.dims))],
        "filter_options": filter_options,
        "table_preview": table_preview,
        "narrative": narrative_text,
        "columns_data": columns_data,
    }
