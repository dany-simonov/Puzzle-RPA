import io
import json
from datetime import date
from typing import Literal

import polars as pl
import xlsxwriter

from backend.engine import stats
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

    workbook.close()
    return buf.getvalue()


def export_html(state: State) -> str:
    """
    Generates a completely standalone interactive HTML dashboard file.
    Opens locally on any browser without any server connection needed.
    """
    ws = state.ws
    if not ws:
        return "<html><body><h3>Нет данных для отображения</h3></body></html>"

    df = stats.apply_filters(ws.frame(), state.controls.get("filters", {}))
    # Convert dates to ISO strings for JSON
    rows = []
    for r in df.iter_rows(named=True):
        rows.append({k: (v.isoformat() if isinstance(v, date) else v) for k, v in r.items()})

    schema = ws.schema()
    kpi_list = stats.kpi_snapshot(ws, list(state.kpis), state.controls, state.fetch)
    charts_json = json.dumps(list(state.charts), ensure_ascii=False)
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
    <p class="subtitle">{query} • Выгружено: {len(rows)} строк</p>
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
      const card = document.createElement('div');
      card.className = 'chart-card';
      const chartId = 'chart-slot-' + c.slot;
      card.innerHTML = `<div class="chart-title">${{c.title || ('График ' + c.slot)}}</div><div id="${{chartId}}" style="height:320px;"></div>`;
      chartsBox.appendChild(card);

      // Simple standalone chart render
      renderChart(chartId, c, data, controls);
    }});

    function renderChart(id, c, rows, ctrl) {{
      const dim = c.dim === '$slice' ? (ctrl.slice || 'region') : c.dim;
      const metric = c.metrics && c.metrics[0] ? c.metrics[0] : 'fact_amount';
      
      // Aggregation
      const agg = {{}};
      rows.forEach(r => {{
        const k = r[dim] || 'Не определено';
        agg[k] = (agg[k] || 0) + (Number(r[metric]) || 0);
      }});

      let keys = Object.keys(agg);
      if (c.sort_by) {{
        keys.sort((a,b) => (agg[b] || 0) - (agg[a] || 0));
      }}
      if (c.top_n) {{
        keys = keys.slice(0, c.top_n);
      }}

      const vals = keys.map(k => agg[k]);
      let traces = [];
      let layout = {{
        margin: {{ t: 20, r: 20, l: 50, b: 50 }},
        paper_bgcolor: 'transparent',
        plot_bgcolor: 'transparent',
        font: {{ family: 'Segoe UI, sans-serif', size: 12, color: '#475569' }}
      }};

      if (c.type === 'donut') {{
        traces = [{{
          labels: keys, values: vals, type: 'pie', hole: 0.5,
          marker: {{ colors: ['#2563EB', '#3B82F6', '#60A5FA', '#93C5FD', '#BFDBFE', '#CBD5E1'] }}
        }}];
      }} else if (c.type === 'hbar') {{
        traces = [{{
          x: vals.reverse(), y: keys.reverse(), type: 'bar', orientation: 'h',
          marker: {{ color: '#2563EB' }}
        }}];
      }} else if (c.type === 'line') {{
        traces = [{{
          x: keys, y: vals, type: 'scatter', mode: 'lines+markers',
          line: {{ color: '#2563EB', width: 3 }},
          marker: {{ size: 6 }}
        }}];
      }} else {{
        traces = [{{
          x: keys, y: vals, type: 'bar',
          marker: {{ color: '#2563EB', line: {{ width: 0 }} }}
        }}];
      }}

      Plotly.newPlot(id, traces, layout, {{ responsive: true, displayModeBar: false }});
    }}
  </script>
</body>
</html>"""
