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
