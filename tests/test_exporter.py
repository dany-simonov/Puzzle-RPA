from datetime import date

import polars as pl
import pytest

from backend.engine.exporter import export_csv, export_html, export_xlsx
from backend.engine.session import State
from backend.engine.workspace import Workspace


def make_dummy_state():
    df = pl.DataFrame({
        "period": [date(2025, 1, 1), date(2025, 2, 1)],
        "region": ["Центральный", "Уральский"],
        "plan_amount": [1000.0, 2000.0],
        "fact_amount": [1200.0, 1900.0],
    })
    ws = Workspace(df, ("period", "region"), ("plan_amount", "fact_amount"))
    return State(
        ws=ws,
        title="Тестовый дашборд",
        query="План-факт по регионам",
        charts=(
            {"slot": 1, "type": "grouped_bar", "title": "План-факт", "dim": "period", "metrics": ["fact_amount"]},
        ),
        controls={"filters": {}, "slice": "region"},
        kpis=(
            {"id": "k1", "label": "Факт", "metric": "fact_amount", "fmt": "money"},
        ),
    )


def test_export_csv():
    state = make_dummy_state()
    csv_bytes = export_csv(state.ws.frame())
    assert csv_bytes.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM
    assert "Центральный".encode("utf-8") in csv_bytes


def test_export_xlsx():
    state = make_dummy_state()
    xlsx_bytes = export_xlsx(state)
    assert len(xlsx_bytes) > 2000  # valid binary ZIP/xlsx header
    assert xlsx_bytes[:4] == b"PK\x03\x04"
    # Ensure drawing/chart parts are present in the XLSX package
    assert b"drawings/drawing" in xlsx_bytes or b"charts/chart" in xlsx_bytes


def test_export_html():
    state = make_dummy_state()
    html_text = export_html(state)
    assert "<!DOCTYPE html>" in html_text
    assert "Тестовый дашборд" in html_text
    assert "Центральный" in html_text
    assert "Plotly" in html_text
    assert "renderChart" in html_text
