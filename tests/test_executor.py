import pytest

from backend.dsl.models import Plan
from backend.engine.executor import Executor
from backend.engine.session import Session
from backend.storage.repo import Store


def plan(*cmds, **kw):
    return Plan.model_validate({"commands": list(cmds), **kw})


@pytest.fixture()
def env(source, tmp_path):
    store = Store(tmp_path / "d.sqlite", tmp_path / "snaps")
    return Executor(source, store), Session(), store


def types(events):
    return [e["type"] for e in events]


FETCH = {"cmd": "FETCH_BASE_TABLE", "dims": ["period", "region", "outlet", "product"],
         "measures": ["plan_amount", "fact_amount"], "period": {"kind": "last_year"}}


def test_full_dialog_scenario(env):
    ex, s, store = env
    ev = ex.run(s, plan(FETCH, {"cmd": "BUILD_DASHBOARD", "title": "Продажи Q3"}), "Собери дашборд")
    assert types(ev) == ["fetch_info", "table", "dashboard"]
    st = s.state
    assert st.has_dashboard and len(st.charts) == 4 and st.title == "Продажи Q3"
    assert len(st.controls["filters"]["period"]) == 12
    assert st.fetch["context_from"] < st.fetch["date_from"]

    ev = ex.run(s, plan({"cmd": "ADD_CALC_COLUMN", "name": "exec_pct_col", "label": "Выполнение, %",
                          "formula": {"op": "mul", "args": [{"op": "div", "args": [{"op": "col", "name": "fact_amount"}, {"op": "col", "name": "plan_amount"}]}, {"op": "const", "value": 100}]}}))
    assert types(ev) == ["calc", "table"] and ev[1]["highlight"] == "exec_pct_col"

    ev = ex.run(s, plan({"cmd": "BIND_CHART_SPEC", "slot": 3, "sort_by": "exec_pct_col", "metrics": ["exec_pct_col"]}))
    assert types(ev) == ["dashboard"]
    chart3 = next(c for c in s.state.charts if c["slot"] == 3)
    assert chart3["metrics"] == ["exec_pct_col"] and chart3["sort_by"] == "exec_pct_col"

    ev = ex.run(s, plan({"cmd": "CONFIGURE_CONTROLS", "filters": {"region": ["Центральный"]}, "slice": "outlet"}))
    assert s.state.controls["filters"]["region"] == ["Центральный"] and s.state.controls["slice"] == "outlet"

    ev = ex.run(s, plan({"cmd": "SAVE_DASHBOARD", "name": "Продажи Q3"}))
    assert types(ev) == ["saved"] and s.state.dashboard_id

    ev = ex.run(s, plan({"cmd": "LIST_DASHBOARDS"}))
    assert ev[0]["items"][0]["title"] == "Продажи Q3"
    assert ev[0]["items"][0]["kpis"]

    ex2, s2 = Executor(ex.source, store), Session()
    ev = ex2.run(s2, plan({"cmd": "OPEN_DASHBOARD", "name": "продажи q3"}))
    assert types(ev) == ["dashboard"]
    assert s2.state.controls["filters"]["region"] == ["Центральный"]
    assert [c.name for c in s2.state.ws.calc] == ["exec_pct_col"]
    assert s2.state.ws.frame().height == s.state.ws.frame().height

    ev = ex2.run(s2, plan({"cmd": "COPY_DASHBOARD", "new_name": "Эксперимент"}))
    assert types(ev) == ["copied"]
    ev = ex2.run(s2, plan({"cmd": "RENAME_DASHBOARD", "new_name": "Эксперимент 2"}))
    assert ev[0]["meta"]["title"] == "Эксперимент 2"
    ev = ex2.run(s2, plan({"cmd": "DELETE_DASHBOARD"}))
    assert types(ev) == ["deleted"]
    assert [i["title"] for i in store.list()] == ["Продажи Q3"]

    ev = ex2.run(s2, plan({"cmd": "LIST_DASHBOARDS", "query": "скидки"}))
    assert ev[0]["items"] == []
    ev = ex2.run(s2, plan({"cmd": "LIST_DASHBOARDS", "query": "выполнение план"}))
    assert len(ev[0]["items"]) == 1


def test_undo_redo_history(env):
    ex, s, _ = env
    ex.run(s, plan(FETCH, {"cmd": "BUILD_DASHBOARD"}))
    ex.run(s, plan({"cmd": "ADD_CALC_COLUMN", "name": "d", "label": "Откл", "formula": {"op": "sub", "args": [{"op": "col", "name": "fact_amount"}, {"op": "col", "name": "plan_amount"}]}}))
    assert len(s.state.ws.calc) == 1
    ex.run(s, plan({"cmd": "UNDO"}))
    assert len(s.state.ws.calc) == 0
    ex.run(s, plan({"cmd": "REDO"}))
    assert len(s.state.ws.calc) == 1


def test_error_rolls_back_whole_plan(env):
    ex, s, _ = env
    ex.run(s, plan(FETCH))
    before = s.ptr
    ev = ex.run(s, plan({"cmd": "ADD_CALC_COLUMN", "name": "ok", "label": "ok", "formula": {"op": "col", "name": "fact_amount"}},
                         {"cmd": "ADD_CALC_COLUMN", "name": "bad", "label": "bad", "formula": {"op": "col", "name": "nope"}}))
    assert ev[-1]["type"] == "error" and s.ptr == before and not s.state.ws.calc


def test_clarify_and_not_found(env):
    ex, s, _ = env
    ev = ex.run(s, plan({"cmd": "FETCH_BASE_TABLE", "dims": ["period", "client"], "measures": ["fact_amount", "discount_amount"],
                          "filters": {"client": ["Сибирск"]}}))
    assert ev[0]["type"] == "clarify" and len(ev[0]["options"]) > 1
    ev = ex.run(s, plan({"cmd": "FETCH_BASE_TABLE", "dims": ["period", "client"], "measures": ["fact_amount"],
                          "filters": {"client": ["ЗЗЗЗЗ несуществующий"]}}))
    assert ev[0]["type"] == "error"


def test_security_block_and_audit(env):
    ex, s, _ = env
    ev = ex.run(s, plan({"cmd": "CLARIFY_INTENT", "question": "x"}), "ok")
    assert ev[0]["type"] == "clarify"
    ev = ex.run(s, plan({"cmd": "SAVE_DASHBOARD", "name": "DROP TABLE sales"}), "удали таблицу")
    assert ev[0]["type"] == "security" and ev[0]["level"] == 1


def test_discount_dashboard_with_client(env):
    ex, s, _ = env
    ev = ex.run(s, plan({"cmd": "FETCH_BASE_TABLE", "dims": ["period", "client", "reason"], "measures": ["fact_amount", "discount_amount"],
                          "period": {"kind": "last_year"}}, {"cmd": "BUILD_DASHBOARD"}))
    assert ev[-1]["type"] == "dashboard" and s.state.preset == "discounts"
    assert s.state.charts[1]["dim"] == "reason"
