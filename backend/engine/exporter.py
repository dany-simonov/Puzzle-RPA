import io
import json
from datetime import date
from typing import Literal

import polars as pl
import xlsxwriter

from backend.engine import builtins, formulas, presets, stats
from backend.engine.registry import DIMS, MEASURES
from backend.engine.session import State


def export_csv(df: pl.DataFrame) -> bytes:
    buf = io.BytesIO()
    # Write UTF-8 BOM so Excel opens Russian characters properly
    buf.write(b"\xef\xbb\xbf")
    df.write_csv(buf)
    return buf.getvalue()


def export_xlsx(state: State) -> bytes:
    buf = io.BytesIO()
    workbook = xlsxwriter.Workbook(buf, {"in_memory": True})

    # Formats
    header_fmt = workbook.add_format({
        "bold": True,
        "bg_color": "#2563EB",
        "font_color": "#FFFFFF",
        "border": 1,
        "font_name": "Segoe UI",
        "font_size": 10,
        "align": "center",
        "valign": "vcenter",
    })
    title_fmt = workbook.add_format({
        "bold": True,
        "font_size": 14,
        "font_name": "Segoe UI",
        "font_color": "#1E293B",
    })
    kpi_val_fmt = workbook.add_format({
        "bold": True,
        "font_size": 12,
        "font_name": "Segoe UI",
        "font_color": "#0F172A",
    })
    kpi_lbl_fmt = workbook.add_format({
        "font_size": 9,
        "font_name": "Segoe UI",
        "font_color": "#64748B",
    })
    num_fmt = workbook.add_format({"num_format": "#,##0.00", "font_name": "Segoe UI", "font_size": 10})
    int_fmt = workbook.add_format({"num_format": "#,##0", "font_name": "Segoe UI", "font_size": 10})
    pct_fmt = workbook.add_format({"num_format": "0.0%", "font_name": "Segoe UI", "font_size": 10})
    money_fmt = workbook.add_format({"num_format": "#,##0 ₽", "font_name": "Segoe UI", "font_size": 10})
    text_fmt = workbook.add_format({"font_name": "Segoe UI", "font_size": 10})
    date_fmt = workbook.add_format({"num_format": "yyyy-mm-dd", "font_name": "Segoe UI", "font_size": 10})

    # Sheet 1: Dashboard Summary & KPIs
    ws_kpi = workbook.add_worksheet("Сводка и KPI")
    ws_kpi.hide_gridlines(False)
    ws_kpi.write("A1", state.title or "Аналитический отчет Puzzle RPA", title_fmt)
    ws_kpi.write("A2", f"Запрос: {state.query}", text_fmt)
    ws_kpi.write("A3", f"Период: {state.fetch.get('period_label', 'весь период')}", text_fmt)

    # Write KPIs
    ws_kpi.write("A5", "Ключевые показатели (KPI):", header_fmt)
    ws_kpi.write("B5", "Значение", header_fmt)
    r = 5
    if state.ws:
        kpi_list = stats.kpi_snapshot(state.ws, list(state.kpis), state.controls, state.fetch)
        for k in kpi_list:
            ws_kpi.write(r, 0, k["label"], kpi_lbl_fmt)
            ws_kpi.write(r, 1, k["text"], kpi_val_fmt)
            r += 1

    ws_kpi.set_column("A:A", 35)
    ws_kpi.set_column("B:B", 25)

    # Sheet 2: Flat Table Data
    ws_data = workbook.add_worksheet("Данные таблицы")
    if state.ws:
        df = stats.apply_filters(state.ws.frame(), state.controls.get("filters", {}))
        schema = state.ws.schema()
        col_meta = {c["name"]: c for c in schema}

        # Write Headers
        for c_idx, col_name in enumerate(df.columns):
            meta = col_meta.get(col_name, {})
            label = meta.get("label", col_name)
            ws_data.write(0, c_idx, label, header_fmt)

        # Write Rows
        for r_idx, row in enumerate(df.iter_rows()):
            for c_idx, val in enumerate(row):
                col_name = df.columns[c_idx]
                meta = col_meta.get(col_name, {})
                fmt_kind = meta.get("fmt") or ("money" if "amount" in col_name else ("int" if "qty" in col_name or "cnt" in col_name else "number"))

                if val is None:
                    ws_data.write(r_idx + 1, c_idx, "", text_fmt)
                elif isinstance(val, (date,)):
                    ws_data.write_datetime(r_idx + 1, c_idx, val, date_fmt)
                elif isinstance(val, (int, float)):
                    if fmt_kind == "percent":
                        ws_data.write_number(r_idx + 1, c_idx, val / 100.0 if abs(val) > 1.5 else val, pct_fmt)
                    elif fmt_kind == "money":
                        ws_data.write_number(r_idx + 1, c_idx, val, money_fmt)
                    elif fmt_kind == "int":
                        ws_data.write_number(r_idx + 1, c_idx, int(val), int_fmt)
                    else:
                        ws_data.write_number(r_idx + 1, c_idx, val, num_fmt)
                else:
                    ws_data.write_string(r_idx + 1, c_idx, str(val), text_fmt)

        ws_data.autofilter(0, 0, df.height, len(df.columns) - 1)
        for i, col in enumerate(df.columns):
            ws_data.set_column(i, i, max(len(col_meta.get(col, {}).get("label", col)) + 4, 14))

        # Insert Native Excel Column Chart onto the Summary & KPI sheet
        if df.height > 0:
            try:
                chart = workbook.add_chart({"type": "column"})
                dim_col_idx = 0
                measure_col_idx = 1
                for idx, col in enumerate(df.columns):
                    if col in ("region", "outlet", "product", "contract", "period"):
                        dim_col_idx = idx
                    elif "amount" in col or "fact" in col:
                        measure_col_idx = idx
                        break

                limit_rows = min(df.height, 12)
                chart.add_series({
                    "name":       ["Данные таблицы", 0, measure_col_idx],
                    "categories": ["Данные таблицы", 1, dim_col_idx, limit_rows, dim_col_idx],
                    "values":     ["Данные таблицы", 1, measure_col_idx, limit_rows, measure_col_idx],
                    "fill":       {"color": "#2563EB"},
                })
                chart.set_title({"name": state.title or "Сводный график показателей"})
                chart.set_legend({"position": "none"})
                chart.set_size({"width": 580, "height": 330})
                ws_kpi.insert_chart("D5", chart)
            except Exception:
                pass

    workbook.close()
    return buf.getvalue()


def compute_charts_for_export(state: State) -> list[dict]:
    ws = state.ws
    if not ws:
        return []
    df_filtered = stats.apply_filters(ws.frame(), state.controls.get("filters", {}))
    slice_dim = state.controls.get("slice") or presets.default_slice(state.preset or "plan_fact", list(ws.dims))

    chart_payloads = []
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

        if c.get("last_period") and "period" in target_df.columns:
            max_period = target_df["period"].max()
            if max_period is not None:
                target_df = target_df.filter(pl.col("period") == max_period)

        if dim == "period":
            if granularity == "quarter":
                group_col = "quarter_label"
                target_df = target_df.with_columns(
                    pl.concat_str([
                        pl.col("period").dt.year().cast(pl.Utf8),
                        pl.lit("-Q"),
                        pl.col("period").dt.quarter().cast(pl.Utf8),
                    ]).alias(group_col)
                )
            elif granularity == "year":
                group_col = "year_label"
                target_df = target_df.with_columns(
                    pl.col("period").dt.year().cast(pl.Utf8).alias(group_col)
                )

        # Heatmap support in exporter
        if ctype == "heatmap":
            try:
                heat_slice = slice_dim if slice_dim in target_df.columns else "region"
                heat_dims = [heat_slice, "period"]
                h_sums = [pl.col(m).sum().alias(m) for m in ws.measures if m in target_df.columns]
                h_df = target_df.group_by(heat_dims, maintain_order=True).agg(h_sums)
                for b_name, b_spec in builtins.available(ws.measures).items():
                    if b_name not in h_df.columns:
                        h_df = formulas.compute_column(h_df, heat_dims, b_name, formulas.normalize(b_spec["formula"]), ws.step_months)
                for calc_col in ws.calc:
                    h_df = formulas.compute_column(h_df, heat_dims, calc_col.name, calc_col.formula, ws.step_months)

                target_metric = metrics[0] if metrics and metrics[0] in h_df.columns else ("exec_pct" if "exec_pct" in h_df.columns else "fact_amount")
                x_periods = sorted(h_df["period"].unique().to_list())
                x_labels = [d.isoformat() if isinstance(d, date) else str(d) for d in x_periods]
                y_slices = sorted(h_df[heat_slice].unique().to_list())

                lookup = {}
                for row in h_df.iter_rows(named=True):
                    p_val = row["period"].isoformat() if isinstance(row["period"], date) else str(row["period"])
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
                pass

        try:
            agg_sums = [pl.col(m).sum().alias(m) for m in ws.measures if m in target_df.columns]
            chart_df = target_df.group_by(group_col, maintain_order=True).agg(agg_sums)
            # Built-in metrics (exec_pct, diff_abs, diff_pct, disc_pct, avg_check)
            for b_name, b_spec in builtins.available(ws.measures).items():
                if b_name not in chart_df.columns:
                    chart_df = formulas.compute_column(chart_df, [group_col], b_name, formulas.normalize(b_spec["formula"]), ws.step_months)
            for calc_col in ws.calc:
                chart_df = formulas.compute_column(chart_df, [group_col], calc_col.name, calc_col.formula, ws.step_months)

            if sort_by and sort_by in chart_df.columns:
                chart_df = chart_df.sort(sort_by, descending=(sort_dir == "desc"))
            elif group_col in ("period", "quarter_label", "year_label"):
                chart_df = chart_df.sort(group_col)

            if top_n:
                chart_df = chart_df.head(top_n)

            labels = [v.isoformat() if isinstance(v, date) else str(v) for v in chart_df[group_col].to_list()]
            series_data = {}
            for m in metrics:
                if m in chart_df.columns:
                    series_data[m] = [None if v is None else round(float(v), 2) for v in chart_df[m].to_list()]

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
                    "fmt": ws.calc_map()[m].fmt if m in ws.calc_map() else (builtins.BUILTINS[m]["fmt"] if m in builtins.BUILTINS else ("money" if "amount" in m else "number")),
                } for m in metrics if m in chart_df.columns],
                "top_n": top_n,
                "threshold": c.get("threshold"),
            })
        except Exception:
            continue
    return chart_payloads


def export_html(state: State, chart_payloads: list[dict] | None = None) -> str:
    """
    Generates a completely standalone interactive HTML dashboard file.
    Opens locally on any browser without any server connection needed.
    """
    ws = state.ws
    if not ws:
        return "<html><body><h3>Нет данных для отображения</h3></body></html>"

    df = stats.apply_filters(ws.frame(), state.controls.get("filters", {}))
    total_row_count = df.height
    sample_df = df.head(500)
    rows = []
    for r in sample_df.iter_rows(named=True):
        rows.append({k: (v.isoformat() if isinstance(v, date) else v) for k, v in r.items()})

    schema = ws.schema()
    kpi_list = stats.kpi_snapshot(ws, list(state.kpis), state.controls, state.fetch)

    if chart_payloads is None:
        chart_payloads = compute_charts_for_export(state)

    charts_json = json.dumps(chart_payloads, ensure_ascii=False)
    controls_json = json.dumps(state.controls, ensure_ascii=False)
    kpi_json = json.dumps(kpi_list, ensure_ascii=False)
    schema_json = json.dumps(schema, ensure_ascii=False)
    data_json = json.dumps(rows, ensure_ascii=False)

    title = state.title or "Puzzle RPA BI Dashboard"
    query = state.query or ""

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title} — Puzzle RPA BI</title>
  <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
  <style>
    :root {{
      --bg: #F8FAFC;
      --card-bg: #FFFFFF;
      --text: #0F172A;
      --text-muted: #64748B;
      --border: #E2E8F0;
      --primary: #2563EB;
      --primary-light: #EFF6FF;
      --success: #10B981;
      --danger: #EF4444;
      --radius: 12px;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
    body {{ background: var(--bg); color: var(--text); padding: 24px; }}
    .header {{ margin-bottom: 24px; }}
    .badge {{ display: inline-block; padding: 4px 10px; background: #DBEAFE; color: #1E40AF; border-radius: 9999px; font-size: 12px; font-weight: 600; margin-bottom: 8px; }}
    h1 {{ font-size: 24px; font-weight: 700; color: #1E293B; margin-bottom: 4px; }}
    .subtitle {{ color: var(--text-muted); font-size: 14px; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 16px; margin-bottom: 24px; }}
    .kpi-card {{ background: var(--card-bg); border: 1px solid var(--border); border-radius: var(--radius); padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }}
    .kpi-lbl {{ font-size: 13px; color: var(--text-muted); margin-bottom: 6px; }}
    .kpi-val {{ font-size: 22px; font-weight: 700; color: var(--text); }}
    .charts-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(480px, 1fr)); gap: 20px; }}
    .chart-card {{ background: var(--card-bg); border: 1px solid var(--border); border-radius: var(--radius); padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); min-height: 380px; }}
    .chart-title {{ font-size: 15px; font-weight: 600; margin-bottom: 12px; color: #334155; }}
  </style>
</head>
<body>
  <div class="header">
    <span class="badge">Автономный интерактивный отчет • Puzzle RPA</span>
    <h1>{title}</h1>
    <p class="subtitle">{query} • Выгружено: {total_row_count:,} строк</p>
  </div>

  <div class="kpi-grid" id="kpi-container"></div>
  <div class="charts-grid" id="charts-container"></div>

  <script>
    const data = {data_json};
    const schema = {schema_json};
    const kpis = {kpi_json};
    const charts = {charts_json};
    const controls = {controls_json};

    // Render KPIs
    const kpiBox = document.getElementById('kpi-container');
    kpis.forEach(k => {{
      const card = document.createElement('div');
      card.className = 'kpi-card';
      card.innerHTML = `<div class="kpi-lbl">${{k.label}}</div><div class="kpi-val">${{k.text}}</div>`;
      kpiBox.appendChild(card);
    }});

    // Render Charts
    const chartsBox = document.getElementById('charts-container');
    charts.forEach(c => {{
      if (!c.labels || c.labels.length === 0) return;
      const card = document.createElement('div');
      card.className = 'chart-card';
      const chartId = 'chart-slot-' + c.slot;
      card.innerHTML = `<div class="chart-title">${{c.title || ('График ' + c.slot)}}</div><div id="${{chartId}}" style="height:320px;"></div>`;
      chartsBox.appendChild(card);
      renderChart(chartId, c);
    }});

    function renderChart(id, c) {{
      const layout = {{
        margin: {{ t: 25, r: 25, l: 65, b: 50 }},
        paper_bgcolor: 'transparent',
        plot_bgcolor: 'transparent',
        font: {{ family: 'Segoe UI, sans-serif', size: 11, color: '#64748B' }},
        barmode: 'group',
        bargap: 0.24,
        bargroupgap: 0.08,
        showlegend: false,
        legend: {{ orientation: 'h', y: -0.2, x: 0 }},
        xaxis: {{ showgrid: false, tickangle: (c.labels && c.labels.length > 8) ? -30 : 0 }},
        yaxis: {{ gridcolor: '#F1F5F9', zerolinecolor: '#E2E8F0' }}
      }};

      let traces = [];
      if (c.type === 'heatmap') {{
        traces = [{{
          x: c.heatmap_x || c.labels || [],
          y: c.heatmap_y || [],
          z: c.heatmap_z || [],
          type: 'heatmap',
          colorscale: [
            [0.0, '#EF4444'],
            [0.85, '#F59E0B'],
            [1.0, '#10B981'],
            [1.2, '#047857']
          ],
          colorbar: {{ title: '%', thickness: 10 }}
        }}];
        layout.xaxis.tickangle = 0;
      }} else {{
        const keys = Object.keys(c.series || {{}});
        if (keys.length === 0) return;
        layout.showlegend = keys.length > 1;

        if (c.type === 'donut') {{
          const metricName = keys[0];
          traces = [{{
            labels: c.labels,
            values: c.series[metricName],
            type: 'pie',
            hole: 0.55,
            textinfo: 'percent',
            textposition: 'inside',
            insidetextorientation: 'radial',
            hoverinfo: 'label+value+percent',
            outsidetextfont: {{ color: 'transparent' }},
            insidetextfont: {{ color: '#FFFFFF', size: 11 }},
            marker: {{ colors: ['#1A56DB', '#00D2B4', '#6366F1', '#0EA5E9', '#F59E0B', '#94A3B8'] }}
          }}];
          layout.uniformtext = {{ mode: 'hide', minsize: 9 }};
          layout.showlegend = true;
          layout.legend = {{ orientation: 'h', yanchor: 'top', y: -0.15, xanchor: 'center', x: 0.5, font: {{ size: 10, color: '#64748B' }} }};
          layout.margin = {{ t: 15, r: 20, l: 20, b: 45, pad: 2 }};
        }} else if (c.type === 'hbar') {{
          const metricName = keys[0];
          traces = [{{
            x: c.series[metricName],
            y: c.labels,
            type: 'bar',
            orientation: 'h',
            marker: {{ color: '#2563EB' }}
          }}];
          layout.yaxis.autorange = 'reversed';
        }} else if (c.type === 'line') {{
          keys.forEach((k, idx) => {{
            traces.push({{
              name: (c.metrics_meta && c.metrics_meta[idx] ? c.metrics_meta[idx].label : k),
              x: c.labels,
              y: c.series[k],
              type: 'scatter',
              mode: 'lines+markers',
              line: {{ width: 3, color: idx === 0 ? '#2563EB' : '#10B981' }},
              marker: {{ size: 6 }}
            }});
          }});
          if (c.threshold) {{
            layout.shapes = [{{
              type: 'line', xref: 'paper', x0: 0, x1: 1, y0: c.threshold, y1: c.threshold,
              line: {{ color: '#EF4444', width: 2, dash: 'dot' }}
            }}];
          }}
        }} else {{
          const palette = ['#2563EB', '#93C5FD', '#10B981'];
          keys.forEach((k, idx) => {{
            traces.push({{
              name: (c.metrics_meta && c.metrics_meta[idx] ? c.metrics_meta[idx].label : k),
              x: c.labels,
              y: c.series[k],
              type: 'bar',
              marker: {{ color: palette[idx % palette.length] }}
            }});
          }});
        }}
      }}

      Plotly.newPlot(id, traces, layout, {{ responsive: true, displayModeBar: false }});
    }}
  </script>
</body>
</html>"""
