from datetime import date

import polars as pl
import pytest

from backend.engine import formulas
from backend.engine.workspace import Workspace

col = lambda n: {"op": "col", "name": n}
const = lambda v: {"op": "const", "value": v}


def make_ws():
    rows = []
    for m in (1, 2, 3):
        for reg, plan, fact in (("A", 100.0, 80.0), ("B", 50.0, 60.0)):
            rows.append((date(2025, m, 1), reg, plan * m, fact * m))
    rows.append((date(2025, 1, 1), "C", 0.0, 10.0))
    df = pl.DataFrame(rows, schema=["period", "region", "plan_amount", "fact_amount"], orient="row")
    return Workspace(df, ("period", "region"), ("plan_amount", "fact_amount"))


def test_diff_and_safe_division():
    ws = make_ws().add_calc("diff_abs", "Отклонение", {"op": "sub", "args": [col("fact_amount"), col("plan_amount")]})
    ws = ws.add_calc("exec_pct", "Выполнение, %", {"op": "mul", "args": [{"op": "div", "args": [col("fact_amount"), col("plan_amount")]}, const(100)]})
    df = ws.frame()
    a = df.filter((pl.col("region") == "A") & (pl.col("period") == date(2025, 1, 1))).row(0, named=True)
    assert a["diff_abs"] == -20.0 and a["exec_pct"] == pytest.approx(80.0)
    c = df.filter(pl.col("region") == "C").row(0, named=True)
    assert c["exec_pct"] is None
    assert ws.calc_map()["exec_pct"].fmt == "percent"


def test_mom_pct_change():
    ws = make_ws().add_calc("mom", "МоМ", {"op": "pct_change", "arg": col("fact_amount")})
    df = ws.frame().filter(pl.col("region") == "A").sort("period")
    assert df["mom"][0] is None
    assert df["mom"][1] == pytest.approx(100.0)
    assert df["mom"][2] == pytest.approx(50.0)


def test_cumsum_share_rank_stat():
    ws = make_ws()
    ws = ws.add_calc("cum", "Накопительно", {"op": "cumsum", "arg": col("fact_amount")})
    ws = ws.add_calc("sh", "Доля в периоде", {"op": "share", "arg": col("fact_amount"), "within": ["period"]})
    ws = ws.add_calc("rk", "Ранг", {"op": "rank", "arg": col("fact_amount"), "desc": True, "within": ["period"]})
    ws = ws.add_calc("mx", "Макс по региону", {"op": "group_stat", "arg": col("fact_amount"), "stat": "max", "within": ["region"]})
    df = ws.frame()
    a = df.filter(pl.col("region") == "A").sort("period")
    assert a["cum"].to_list() == [80.0, 240.0, 480.0]
    jan = df.filter(pl.col("period") == date(2025, 1, 1))
    assert jan["sh"].sum() == pytest.approx(100.0)
    assert jan.filter(pl.col("region") == "A")["rk"][0] == 1
    assert a["mx"].to_list() == [240.0] * 3
    assert df.height == make_ws().base.height


def test_dag_cascade_on_mutate():
    ws = make_ws().add_calc("d", "Откл", {"op": "sub", "args": [col("fact_amount"), col("plan_amount")]})
    ws = ws.add_calc("bonus", "Бонус", {"op": "mul", "args": [col("d"), const(0.1)]})
    before = ws.frame().filter((pl.col("region") == "A") & (pl.col("period") == date(2025, 1, 1)))["bonus"][0]
    ws = ws.mutate_calc("d", {"op": "sub", "args": [col("fact_amount"), const(0)]})
    after = ws.frame().filter((pl.col("region") == "A") & (pl.col("period") == date(2025, 1, 1)))["bonus"][0]
    assert before == pytest.approx(-2.0) and after == pytest.approx(8.0)
    assert ws.dependents_of("d") == ["bonus"]
    with pytest.raises(formulas.FormulaError):
        ws.remove_calc("d")
    with pytest.raises(formulas.FormulaError):
        ws.mutate_calc("d", {"op": "col", "name": "bonus"})


@pytest.mark.parametrize("bad", [
    {"op": "col", "name": "nope"},
    {"op": "python", "code": "__import__('os')"},
    {"op": "div", "args": [col("fact_amount")]},
    {"op": "const", "value": "1; DROP"},
    {"op": "lag", "arg": col("fact_amount"), "n": 1000},
    {"op": "group_stat", "arg": col("fact_amount"), "stat": "mode"},
    {"op": "share", "arg": col("fact_amount"), "within": ["outlet"]},
])
def test_invalid_formulas_rejected(bad):
    with pytest.raises(formulas.FormulaError):
        make_ws().add_calc("x", "x", bad)


def test_name_collision_and_slug():
    ws = make_ws().add_calc("Процент выполнения", "Процент выполнения", {"op": "col", "name": "fact_amount"})
    assert ws.calc[0].name == "procent_vypolneniya"
    ws = ws.add_calc("procent_vypolneniya", "Другая", col("plan_amount"))
    assert ws.calc[1].name == "procent_vypolneniya_2"


def test_lag_requires_period():
    df = pl.DataFrame({"region": ["A"], "fact_amount": [1.0]})
    ws = Workspace(df, ("region",), ("fact_amount",))
    with pytest.raises(formulas.FormulaError):
        ws.add_calc("m", "m", {"op": "pct_change", "arg": col("fact_amount")})
