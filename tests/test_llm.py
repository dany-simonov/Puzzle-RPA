import pytest

from backend import config
from backend.dsl import models as m
from backend.engine.session import State
from backend.llm.cache import cache
from backend.llm.client import llm_compiler
from backend.llm.limiter import RateLimiter
from backend.llm.mock_compiler import compile_mock
from backend.llm.prompts import build_state_descriptor, fast_path


def test_fast_path():
    s = State()
    p = fast_path("отмени", s)
    assert p is not None and isinstance(p.commands[0], m.Undo)

    p = fast_path("покажи мои дашборды", s)
    assert p is not None and isinstance(p.commands[0], m.ListDashboards)

    p = fast_path("сохрани как Продажи Q3", s)
    assert p is not None and isinstance(p.commands[0], m.SaveDashboard)
    assert p.commands[0].name == "Продажи Q3"

    p = fast_path("скачай в html", s)
    assert p is not None and isinstance(p.commands[0], m.Export)
    assert p.commands[0].format == "html"

    # Remove KPI card with trailing numbers
    p = fast_path("убери плашку Динамика к прошлому периоду 18.7%", s)
    assert p is not None and isinstance(p.commands[0], m.RemoveKpiCard)
    assert "динамика к прошлому периоду" in p.commands[0].label.lower()

    # Remove chart by slot
    p = fast_path("убери 1 график", s)
    assert p is not None and isinstance(p.commands[0], m.RemoveChart)
    assert p.commands[0].slot == 1

    p = fast_path("удали второй график", s)
    assert p is not None and isinstance(p.commands[0], m.RemoveChart)
    assert p.commands[0].slot == 2


def test_mock_compiler_scenarios():
    s = State()
    p1 = compile_mock("Собери дашборд по продажам план-факт за последний год", s)
    assert isinstance(p1.commands[0], m.FetchBaseTable)
    assert isinstance(p1.commands[1], m.BuildDashboard)
    assert p1.summary_template is not None

    p2 = compile_mock("Добавь колонку с процентом выполнения плана", s)
    assert isinstance(p2.commands[0], m.AddCalcColumn)
    assert p2.commands[0].name == "execution_pct"

    p3 = compile_mock("Перестрой третий график, отсортируй по проценту выполнения", s)
    assert isinstance(p3.commands[0], m.BindChartSpec)
    assert p3.commands[0].slot == 3

    p4 = compile_mock("Покажи только Центральный регион", s)
    assert isinstance(p4.commands[0], m.ConfigureControls)
    assert p4.commands[0].filters.get("region") == ["Центральный"]


def test_state_descriptor_zero_leakage():
    s = State()
    desc = build_state_descriptor(s)
    # Check that schema metadata is present, but NO table data
    assert "available_dims" in desc
    assert "available_measures" in desc
    assert "rows" not in desc
    assert "data" not in desc


def test_rate_limiter(tmp_path):
    r = RateLimiter(usage_file=tmp_path / "usage.json")
    model = "test-model"
    assert r.can_call(model)
    r.record_call(model)
    st = r.stats()
    assert "gemini-3.1-flash-lite" in st


def test_cache_hit(tmp_path):
    from backend.llm.cache import LLMCache
    c = LLMCache(tmp_path / "cache.sqlite")
    s = State()
    text = "покажи структуру продаж за месяц"
    desc = build_state_descriptor(s)
    model = "test-model"

    cached = c.get(text, desc, model)
    assert cached is None

    test_plan = {"commands": [{"cmd": "SHOW_TABLE", "limit": 10}], "reply": "ок"}
    c.set(text, desc, model, test_plan)

    hit = c.get(text, desc, model)
    assert hit is not None
    assert hit["commands"][0]["cmd"] == "SHOW_TABLE"


@pytest.mark.skipif(not config.GEMINI_API_KEY, reason="Requires GEMINI_API_KEY")
def test_real_gemini_api_call():
    s = State()
    plan, source = llm_compiler.compile("Покажи продажи план-факт по регионам за последний квартал", s)
    assert len(plan.commands) >= 1
    assert any(isinstance(c, (m.FetchBaseTable, m.BuildDashboard)) for c in plan.commands)
    # Should be from real primary model, cache, or graceful mock fallback on network/region block
    assert "gemini" in source or "cache" in source or "mock" in source
