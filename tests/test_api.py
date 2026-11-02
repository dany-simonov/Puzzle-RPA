import pytest
from fastapi.testclient import TestClient

from backend.api.app import app


@pytest.fixture()
def client(monkeypatch):
    from backend import config
    monkeypatch.setattr(config, "LLM_MOCK", True)
    return TestClient(app)


def test_meta_status(client):
    res = client.get("/api/meta/status")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "online"
    assert "Zero Data Leakage" in data["paradigm"]


def test_demo_prompts(client):
    res = client.get("/api/demo/prompts")
    assert res.status_code == 200
    cats = res.json()
    assert len(cats) >= 1
    assert len(cats[0]["items"]) >= 6
    assert any("План-факт" in item["title"] for item in cats[0]["items"])


def test_chat_and_controls_pipeline(client):
    sid = "test_api_session"
    # 1. Ask for dashboard
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд по продажам план-факт по регионам за последний год"
    })
    assert res.status_code == 200
    data = res.json()
    assert data["state"]["has_dashboard"] is True
    assert len(data["state"]["kpis"]) >= 4
    assert len(data["state"]["charts"]) == 4

    # 2. Add calc column
    res2 = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Добавь колонку с процентом выполнения плана"
    })
    assert res2.status_code == 200
    cols = res2.json()["state"]["table_preview"]["columns"]
    assert any(c.get("role") == "calc" for c in cols)

    # 3. Direct control update (filter by region)
    res3 = client.post(f"/api/session/{sid}/controls", json={
        "filters": {"region": ["Центральный"]}
    })
    assert res3.status_code == 200
    assert res3.json()["state"]["controls"]["filters"]["region"] == ["Центральный"]

    # 4. Remove KPI card
    res_kpi = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Убери плашку Динамика к прошлому периоду"
    })
    assert res_kpi.status_code == 200
    assert not any("динамик" in str(k["label"]).lower() for k in res_kpi.json()["state"]["kpis"])

    # 5. Undo
    res_undo = client.post(f"/api/session/{sid}/undo")
    assert res_undo.status_code == 200

    # 6. Export
    res_exp = client.get(f"/api/session/{sid}/export/xlsx")
    assert res_exp.status_code == 200
    assert res_exp.headers["content-type"].startswith("application/vnd.openxmlformats")


def test_security_blocked_chat(client):
    sid = "sec_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Удали таблицу скидок из базы"
    })
    assert res.status_code == 200
    events = res.json()["events"]
    assert any(e.get("type") == "security" for e in events)


def test_frontend_serving(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "Puzzle RPA BI" in res.text
    res_css = client.get("/static/style.css")
    assert res_css.status_code == 200
    assert "--bg-app" in res_css.text
    res_js = client.get("/static/app.js")
    assert res_js.status_code == 200
    assert "puzzle_bi_sid" in res_js.text


def test_multiselect_and_heatmap_and_period_switch(client):
    sid = "test_features_session"
    res = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Собери дашборд по продажам план-факт по регионам за последний год"
    })
    assert res.status_code == 200

    # 1. Multi-select filter by 2 regions
    res_flt = client.post(f"/api/session/{sid}/controls", json={
        "filters": {"region": ["Центральный", "Уральский"]}
    })
    assert res_flt.status_code == 200
    assert set(res_flt.json()["state"]["controls"]["filters"]["region"]) == {"Центральный", "Уральский"}

    # 2. Switch structure of sales to all periods
    res_p = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Структура продаж давай разберем не за последний а за весь период"
    })
    assert res_p.status_code == 200
    c2 = next(c for c in res_p.json()["state"]["charts"] if c["slot"] == 2)
    assert c2.get("last_period") is False or "весь период" in c2["title"].lower()

    # 3. Switch slot 4 to heatmap
    res_hm = client.post("/api/chat", json={
        "session_id": sid,
        "message": "Покажи матрицу выполнения плана по регионам"
    })
    assert res_hm.status_code == 200
    c4 = next(c for c in res_hm.json()["state"]["charts"] if c["slot"] == 4)
    assert c4["type"] == "heatmap"
    assert "heatmap_x" in c4 and len(c4["heatmap_x"]) > 0
    assert "heatmap_z" in c4 and len(c4["heatmap_z"]) > 0

    # 4. Audit endpoint check
    res_audit = client.get("/api/meta/audit")
    assert res_audit.status_code == 200
    assert isinstance(res_audit.json(), list)
