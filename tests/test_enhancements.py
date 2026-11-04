import pytest
from fastapi.testclient import TestClient

from backend.api.app import app
from backend.data.source import DataSource
from backend.engine.obt import FetchSpec, fetch


@pytest.fixture()
def client(monkeypatch):
    from backend import config
    monkeypatch.setattr(config, "LLM_MOCK", True)
    return TestClient(app)


def test_contracts_stream_and_dimensions():
    source = DataSource()
    spec = FetchSpec(dims=["contract", "contract_status"], measures=["fact_amount"])
    res = fetch(source, spec)
    assert res.df.height > 0
    assert "contract" in res.df.columns
    assert "contract_status" in res.df.columns
    statuses = res.df["contract_status"].unique().to_list()
    assert "Действует" in statuses or "Завершён" in statuses


def test_bidirectional_cascades(client):
    sid = "test_cascade_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд по продажам план-факт по регионам и точкам за последний год"
    })
    assert res.status_code == 200
    state = res.json()["state"]
    assert "filter_options" in state

    # 1. When region is filtered, outlets should cascade
    res_reg = client.post(f"/api/session/{sid}/controls", json={
        "filters": {"region": ["Центральный"]}
    })
    assert res_reg.status_code == 200
    reg_opts = res_reg.json()["state"]["filter_options"]
    assert len(reg_opts["outlet"]) > 0
    assert len(reg_opts["outlet"]) < len(state["filter_options"]["outlet"])

    # 2. When outlet is filtered, regions should cascade to its parent region
    chosen_outlet = reg_opts["outlet"][0]
    res_out = client.post(f"/api/session/{sid}/controls", json={
        "filters": {"outlet": [chosen_outlet]}
    })
    assert res_out.status_code == 200
    out_opts = res_out.json()["state"]["filter_options"]
    assert "Центральный" in out_opts["region"]
    assert len(out_opts["region"]) == 1


def test_metric_and_view_switchers(client):
    sid = "test_switchers_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд план-факт продаж по регионам за последний год"
    })
    assert res.status_code == 200

    # 1. Switch view to pct
    res_pct = client.post(f"/api/session/{sid}/controls", json={
        "view": "pct"
    })
    assert res_pct.status_code == 200
    st_pct = res_pct.json()["state"]
    assert st_pct["controls"]["view"] == "pct"
    # Chart 2 title should indicate %
    assert "%" in st_pct["charts"][1]["title"]

    # 2. Switch view to dynamics
    res_dyn = client.post(f"/api/session/{sid}/controls", json={
        "view": "dynamics"
    })
    assert res_dyn.status_code == 200
    assert res_dyn.json()["state"]["controls"]["view"] == "dynamics"

    # 3. Switch metric to discount_amount (if available) or fact_amount
    res_m = client.post(f"/api/session/{sid}/controls", json={
        "metric": "fact_amount"
    })
    assert res_m.status_code == 200
    assert res_m.json()["state"]["controls"]["metric"] == "fact_amount"


def test_synchronous_zoom_range(client):
    sid = "test_zoom_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд план-факт продаж по регионам за последний год"
    })
    assert res.status_code == 200

    # Send zoom range
    res_zoom = client.post(f"/api/session/{sid}/controls", json={
        "zoom_range": ["2025-01-01", "2025-06-30"]
    })
    assert res_zoom.status_code == 200
    st_zoom = res_zoom.json()["state"]
    assert st_zoom["controls"]["zoom_range"] == ["2025-01-01", "2025-06-30"]


def test_columns_data_client_compute_payload(client):
    sid = "test_client_compute_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд план-факт продаж по регионам за последний год"
    })
    assert res.status_code == 200
    state = res.json()["state"]
    assert "columns_data" in state
    cd = state["columns_data"]
    assert "period" in cd
    assert "region" in cd
    assert "fact_amount" in cd
    assert len(cd["period"]) == len(cd["fact_amount"])


def test_upload_dataset(client):
    csv_content = "partner,volume\nAlpha,150\nBeta,250\nGamma,350\n"
    res = client.post(
        "/api/data/upload",
        files={"file": ("partners.csv", csv_content.encode("utf-8"), "text/csv")},
        data={"custom_name": "custom_partners"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["table_name"] == "custom_partners"
    assert data["row_count"] == 3
    assert any(c["name"] == "partner" for c in data["columns"])

    # Verify table list
    res_t = client.get("/api/data/tables")
    assert res_t.status_code == 200
    tables = [t["name"] for t in res_t.json()["tables"]]
    assert "custom_partners" in tables


def test_filter_select_all_handling(client):
    sid = "test_select_all_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд план-факт продаж по регионам за последний год",
    })
    assert res.status_code == 200
    state = res.json()["state"]
    all_outlets = state["filter_options"]["outlet"]
    assert len(all_outlets) > 0

    # Test selecting all outlets (cleared filter means all included in backend)
    res_all = client.post(f"/api/session/{sid}/controls", json={
        "filters": {"outlet": []},
    })
    assert res_all.status_code == 200
    st_all = res_all.json()["state"]
    assert len(st_all["filter_options"]["outlet"]) == len(all_outlets)


def test_model_selection_endpoints(client):
    res_list = client.get("/api/models")
    assert res_list.status_code == 200
    data = res_list.json()
    assert "models" in data
    assert any(m["id"] == "gemini-3.1-flash-lite" for m in data["models"])
    assert any(m["id"] == "mock" for m in data["models"])

    res_sel = client.post("/api/models/select", json={"model": "gemini-3.5-flash-lite"})
    assert res_sel.status_code == 200
    assert res_sel.json()["active_model"] == "gemini-3.5-flash-lite"

    # Reset back to default
    client.post("/api/models/select", json={"model": "gemini-3.1-flash-lite"})


def test_region_filter_stability_and_persistence(client):
    sid = "test_stability_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд по продажам: план-факт по регионам и точкам за последний год"
    })
    assert res.status_code == 200
    st_init = res.json()["state"]
    initial_fact_str = next(k["text"] for k in st_init["kpis"] if k["id"] == "kpi_fact")

    # Apply region filter: Дальневосточный
    res_dv = client.post(f"/api/session/{sid}/controls", json={
        "filters": {"region": ["Дальневосточный"], "outlet": [], "product": [], "contract": []}
    })
    assert res_dv.status_code == 200
    st_dv = res_dv.json()["state"]
    dv_fact_str = next(k["text"] for k in st_dv["kpis"] if k["id"] == "kpi_fact")
    
    # Value must be transformed and not equal to full total
    assert dv_fact_str != initial_fact_str
    assert st_dv["controls"]["filters"]["region"] == ["Дальневосточный"]

    # Verify subsequent state query preserves the filter
    res_check = client.get(f"/api/session/{sid}/state")
    assert res_check.status_code == 200
    assert res_check.json()["controls"]["filters"]["region"] == ["Дальневосточный"]


def test_slice_switchers_product_and_contract(client):
    sid = "test_slices_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд по продажам план-факт за последний год"
    })
    assert res.status_code == 200

    # 1. Switch slice to product
    res_prod = client.post(f"/api/session/{sid}/controls", json={"slice": "product"})
    assert res_prod.status_code == 200
    st_prod = res_prod.json()["state"]
    assert st_prod["controls"]["slice"] == "product"
    assert st_prod["charts"][1]["dim"] == "product"
    assert st_prod["charts"][2]["dim"] == "product"

    # 2. Switch slice to contract
    res_cnt = client.post(f"/api/session/{sid}/controls", json={"slice": "contract"})
    assert res_cnt.status_code == 200
    st_cnt = res_cnt.json()["state"]
    assert st_cnt["controls"]["slice"] == "contract"
    assert st_cnt["charts"][1]["dim"] == "contract"
    assert st_cnt["charts"][2]["dim"] == "contract"


def test_filter_with_missing_dimension_no_crash(client):
    sid = "test_safe_filters_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд план-факт продаж по регионам"
    })
    assert res.status_code == 200

    # Send filter for arbitrary nonexistent dimension or empty list - must not crash or rollback
    res_safe = client.post(f"/api/session/{sid}/controls", json={
        "filters": {"nonexistent_dim": ["abc"], "outlet": []}
    })
    assert res_safe.status_code == 200
    assert res_safe.json()["state"]["has_dashboard"] is True


def test_repo_blob_with_custom_uploaded_columns(tmp_path):
    from backend.storage.repo import Store
    from backend.engine.session import State
    from backend.engine.workspace import Workspace
    import polars as pl

    store = Store(db_path=tmp_path / "test_dashboards.sqlite", snap_dir=tmp_path / "snaps")
    df = pl.DataFrame({
        "custom_partner": ["A", "B"],
        "custom_volume": [100.0, 200.0],
    })
    ws = Workspace(df, ("custom_partner",), ("custom_volume",))
    state = State(ws=ws, title="Кастомный дашборд", query="Покажи кастомные данные")
    
    # Must not raise KeyError: 'custom_partner' or 'custom_volume'
    meta = store.save(state, owner="test", title="Кастомный дашборд")
    assert meta["id"] is not None
    assert meta["title"] == "Кастомный дашборд"


def test_stats_apply_filters_with_date_objects():
    from backend.engine.stats import apply_filters
    from datetime import date
    import polars as pl

    df = pl.DataFrame({
        "period": [date(2025, 1, 1), date(2025, 2, 1)],
        "val": [10, 20],
    })
    filtered = apply_filters(df, {"period": [date(2025, 1, 1)]})
    assert filtered.height == 1
    assert filtered["val"][0] == 10


def test_stats_kpi_snapshot_missing_distinct_dimension():
    from backend.engine.stats import kpi_snapshot
    from backend.engine.workspace import Workspace
    import polars as pl

    df = pl.DataFrame({"period": [1], "fact_amount": [100.0]})
    ws = Workspace(df, ("period",), ("fact_amount",))
    # KPI for 'outlet' which is not in columns
    kpis = [{"id": "k1", "label": "Активные точки", "type": "distinct", "dim": "outlet", "where": "fact_amount"}]
    res = kpi_snapshot(ws, kpis, {}, {})
    assert len(res) == 1
    assert res[0]["text"] == "0"


def test_mock_compiler_regions_and_slices():
    from backend.llm.mock_compiler import compile_mock
    from backend.engine.session import State

    st = State(ws=None)

    # Test Far East region
    plan = compile_mock("Выбери дальневосточный регион", st)
    assert plan.commands[0].filters["region"] == ["Дальневосточный"]

    # Test Southern region
    plan = compile_mock("Фильтр по южному региону", st)
    assert plan.commands[0].filters["region"] == ["Южный"]

    # Test Clear filters
    plan = compile_mock("Сбрось фильтры", st)
    assert plan.commands[0].clear_filters == ["*"]

    # Test Contract slice
    plan = compile_mock("Покажи в разрезе договоров", st)
    assert plan.commands[0].slice == "contract"


def test_slice_options_with_custom_dimension():
    from backend.engine.presets import slice_options
    res = slice_options(["period", "region", "custom_dept", "outlet"])
    assert "region" in res
    assert "outlet" in res
    assert "custom_dept" in res
    assert "period" not in res


def test_stress_bugs_nlu_and_logic(client):
    from backend.llm.mock_compiler import compile_mock
    from backend.engine.session import State

    st = State(ws=None)

    # BUG-01: Покажи мои дашборды
    p1 = compile_mock("Покажи мои дашборды", st)
    assert p1.commands[0].cmd == "LIST_DASHBOARDS"

    # BUG-02: Посчитай долю каждого региона в общем объеме (НЕ должно ставить фильтр по региону!)
    p2 = compile_mock("Посчитай долю каждого региона в общем объеме", st)
    assert p2.commands[0].cmd == "ADD_CALC_COLUMN"
    assert p2.commands[0].formula["op"] == "share"
    assert not hasattr(p2.commands[0], "filters")

    # BUG-03: Добавь накопительный итог
    p3 = compile_mock("Добавь накопительный итог", st)
    assert p3.commands[0].cmd == "ADD_CALC_COLUMN"
    assert p3.commands[0].formula["op"] == "cumsum"

    # BUG-04: Посчитай (факт - план) / план * 100
    p4 = compile_mock("Посчитай (факт - план) / план * 100", st)
    assert p4.commands[0].cmd == "ADD_CALC_COLUMN"
    assert p4.commands[0].name == "diff_pct"

    # BUG-05: Удали добавленную колонку (НЕ должно удалять дашборд!)
    p5 = compile_mock("Удали добавленную колонку", st)
    assert p5.commands[0].cmd == "REMOVE_CALC_COLUMN"

    # BUG-06: Покажи продажи за 2035 год (пустые данные без падения)
    p6 = compile_mock("Покажи продажи за 2035 год", st)
    assert p6.commands[0].period.kind == "year"
    assert p6.commands[0].period.year == 2035

    # BUG-07: Последние 3 года по скидкам
    p7 = compile_mock("Покажи по клиентам за последние 3 года, какие скидки делались и почему", st)
    assert p7.commands[0].period.kind == "last_n_months"
    assert p7.commands[0].period.n == 36


def test_api_e2e_stress_bugs(client):
    sid = "test_stress_e2e_sid"

    # 1. Собрать план-факт
    r1 = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд по продажам план-факт за последний год"
    })
    assert r1.status_code == 200
    assert r1.json()["state"]["can_undo"] is True

    # 2. Посчитай долю каждого региона (BUG-02)
    r2 = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Посчитай долю каждого региона в общем объеме"
    })
    assert r2.status_code == 200
    assert any(c["name"] == "share_pct" for c in r2.json()["state"]["table_preview"]["columns"])

    # 3. Добавь накопительный итог (BUG-03)
    r3 = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Добавь накопительный итог"
    })
    assert r3.status_code == 200
    assert any(c["name"] == "cumulative_fact" for c in r3.json()["state"]["table_preview"]["columns"])

    # 4. Удали добавленную колонку (BUG-05)
    r4 = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Удали добавленную колонку"
    })
    assert r4.status_code == 200
    assert not any(c["name"] == "cumulative_fact" for c in r4.json()["state"]["table_preview"]["columns"])

    # 5. Пустой 2035 год (BUG-06)
    r5 = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Покажи продажи за 2035 год"
    })
    assert r5.status_code == 200
    assert r5.json()["state"]["table_preview"]["total_rows"] == 0

    # 6. Скидки за 3 года (BUG-07)
    r6 = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Покажи по клиентам за последние 3 года, какие скидки делались и почему"
    })
    assert r6.status_code == 200
    assert r6.json()["state"]["has_dashboard"] is True


def test_audit_new_fixes_nlu_and_execution(client):
    from backend.llm.mock_compiler import compile_mock
    from backend.engine.session import State

    st = State(ws=None)

    # NEW-08: Underspecified queries trigger Slot Filling
    p_vague = compile_mock("Покажи продажи", st)
    assert p_vague.commands[0].cmd == "CLARIFY_INTENT"
    assert "За год по регионам" in p_vague.commands[0].options
    assert "За квартал по точкам" in p_vague.commands[0].options

    p_vague2 = compile_mock("Собери отчет", st)
    assert p_vague2.commands[0].cmd == "CLARIFY_INTENT"

    # NEW-08 answers
    p_ans = compile_mock("За год по регионам", st)
    assert p_ans.commands[0].cmd == "FETCH_BASE_TABLE"
    assert p_ans.commands[2].slice == "region"

    # NEW-06: Найди дашборд про скидки
    p_find = compile_mock("Найди дашборд про скидки", st)
    assert p_find.commands[0].cmd == "LIST_DASHBOARDS"
    assert "скидк" in p_find.commands[0].query

    # NEW-05: Сделай копию дашборда
    p_copy = compile_mock("Сделай копию дашборда", st)
    assert p_copy.commands[0].cmd == "COPY_DASHBOARD"

    # NEW-04: Переименуй дашборд
    p_ren = compile_mock("Переименуй дашборд в Продажи Q3 финал", st)
    assert p_ren.commands[0].cmd == "RENAME_DASHBOARD"
    assert p_ren.commands[0].new_name == "Продажи Q3 финал"

    # NEW-03: ТОП по проценту выполнения
    p_top = compile_mock("Отсортируй по проценту выполнения и покажи ТОП-10", st)
    bind_cmd = [c for c in p_top.commands if c.cmd == "BIND_CHART_SPEC"][0]
    assert bind_cmd.slot == 3
    assert bind_cmd.metrics in (["execution_pct"], ["exec_pct"])
    assert bind_cmd.sort_by in ("execution_pct", "exec_pct")


def test_api_e2e_new_audit_scenarios(client):
    sid = "test_audit_e2e_sid"

    # 1. Underspecified Slot Filling (NEW-08)
    r_vague = client.post("/api/chat", json={"session_id": sid, "message": "Покажи продажи"})
    assert r_vague.status_code == 200
    events = r_vague.json()["events"]
    assert any(e["type"] == "clarify" for e in events)

    # 2. Build via slot response "За год по регионам"
    r_build = client.post("/api/chat", json={"session_id": sid, "message": "За год по регионам"})
    assert r_build.status_code == 200
    charts = r_build.json()["state"]["charts"]
    assert len(charts) == 4

    # NEW-02: Chart 4 (Динамика выполнения плана) has exec_pct and real points
    chart4 = [c for c in charts if c["slot"] == 4][0]
    assert "exec_pct" in chart4["series"]
    assert len(chart4["labels"]) > 0
    assert len(chart4["series"]["exec_pct"]) == len(chart4["labels"])
    assert all(isinstance(v, (int, float)) for v in chart4["series"]["exec_pct"])

    # 3. NEW-03: Re-sort Chart 3 by execution percentage
    r_sort = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Отсортируй по проценту выполнения и покажи ТОП-10"
    })
    assert r_sort.status_code == 200
    charts_sorted = r_sort.json()["state"]["charts"]
    chart3 = [c for c in charts_sorted if c["slot"] == 3][0]
    assert chart3["metrics_meta"][0]["name"] in ("execution_pct", "exec_pct")
    assert "выполнени" in chart3["title"].lower()

    # 4. NEW-04: Rename active dashboard via chat
    r_ren = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Переименуй дашборд в Продажи Q3 финал"
    })
    assert r_ren.status_code == 200
    assert r_ren.json()["state"]["title"] == "Продажи Q3 финал"

    # 5. NEW-05: Copy dashboard via chat
    r_copy = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Сделай копию дашборда"
    })
    assert r_copy.status_code == 200
    assert any(e["type"] == "copied" for e in r_copy.json()["events"])

    # 6. NEW-06: Find dashboard by keyword in chat
    r_find = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Найди дашборд про скидки"
    })
    assert r_find.status_code == 200
    assert any(e["type"] == "dashboards" for e in r_find.json()["events"])


def test_dynamic_metric_switching_no_error(client):
    sid = "test_dyn_metric_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд по продажам план-факт за последний год"
    })
    assert res.status_code == 200
    init_state = res.json()["state"]
    assert init_state["has_dashboard"] is True

    # 1. Switch to discount_amount (must dynamically fetch, not raise error)
    r_disc = client.post(f"/api/session/{sid}/controls", json={
        "metric": "discount_amount"
    })
    assert r_disc.status_code == 200
    data_disc = r_disc.json()
    assert not any(e.get("type") == "error" for e in data_disc.get("events", []))
    assert data_disc["state"]["controls"]["metric"] == "discount_amount"
    c2 = [c for c in data_disc["state"]["charts"] if c["slot"] == 2][0]
    assert "discount_amount" in c2["series"]

    # 2. Switch to quantity (must dynamically fetch, not raise error)
    r_qty = client.post(f"/api/session/{sid}/controls", json={
        "metric": "quantity"
    })
    assert r_qty.status_code == 200
    data_qty = r_qty.json()
    assert not any(e.get("type") == "error" for e in data_qty.get("events", []))
    assert data_qty["state"]["controls"]["metric"] == "quantity"
    c3 = [c for c in data_qty["state"]["charts"] if c["slot"] == 3][0]
    assert "quantity" in c3["series"]

    # 3. Switch back to default (Auto)
    r_def = client.post(f"/api/session/{sid}/controls", json={
        "metric": "default"
    })
    assert r_def.status_code == 200
    assert r_def.json()["state"]["controls"]["metric"] is None


def test_cache_prevention_headers(client):
    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "no-cache" in r_idx.headers.get("cache-control", "")

    r_css = client.get("/static/style.css")
    assert r_css.status_code == 200
    assert "no-cache" in r_css.headers.get("cache-control", "")


def test_empty_dashboard_save_no_hang(client):
    sid = "test_empty_save_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Сохрани как Старый отчёт"
    })
    assert res.status_code == 200
    data = res.json()
    assert "сначала" in data["reply"].lower() or "постройте" in data["reply"].lower()


def test_lagging_outlets_highlight(client):
    sid = "test_lagging_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Сравни продажи по торговым точкам за год, выдели отстающих"
    })
    assert res.status_code == 200
    data = res.json()
    c3 = [c for c in data["state"]["charts"] if c["slot"] == 3][0]
    assert "отстающ" in c3["title"].lower() or "худш" in c3["title"].lower()
    assert "отстающ" in data["reply"].lower()
    assert "%" in data["reply"]


def test_group_statistics_calc(client):
    sid = "test_group_stats_session"
    client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд продаж за последний год"
    })
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Посчитай среднее, медиану, min/max по группе"
    })
    assert res.status_code == 200
    data = res.json()
    cols = [c["name"] for c in data["state"]["table_preview"]["columns"]]
    assert "avg_fact" in cols
    assert "median_fact" in cols
    assert "min_fact" in cols
    assert "max_fact" in cols


def test_discount_analysis_client_and_reason_columns(client):
    sid = "test_disc_columns_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Покажи по клиентам за последние 3 года, какие скидки делались и почему"
    })
    assert res.status_code == 200
    data = res.json()
    cols = [c["name"] for c in data["state"]["table_preview"]["columns"]]
    assert "client" in cols
    assert "reason" in cols







