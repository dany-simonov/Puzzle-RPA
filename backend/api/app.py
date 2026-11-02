import os
import urllib.parse
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend import config
from backend.api.state_builder import build_ui_state
from backend.data.source import DataSource
from backend.dsl import models as m
from backend.engine.executor import Executor
from backend.engine.exporter import export_csv, export_html, export_xlsx
from backend.engine.session import Session
from backend.guardrails import audit
from backend.llm.client import llm_compiler
from backend.llm.limiter import limiter
from backend.storage.repo import Store

app = FastAPI(title="Puzzle RPA BI Chatbot", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global services
source = DataSource()
store = Store()
executor = Executor(source, store)
sessions: dict[str, Session] = {}


def get_session(sid: str) -> Session:
    if sid not in sessions:
        sessions[sid] = Session(sid)
    return sessions[sid]


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ControlsUpdateRequest(BaseModel):
    filters: Optional[dict[str, list[str]]] = None
    clear_filters: Optional[list[str]] = None
    slice: Optional[str] = None
    metric: Optional[str] = None
    granularity: Optional[str] = None
    view: Optional[str] = None


class RenameRequest(BaseModel):
    new_title: str


@app.post("/api/chat")
async def chat_endpoint(req: ChatRequest):
    session = get_session(req.session_id)
    user_text = req.message.strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="Пустое сообщение")

    # 1. Compile through LLM (or fast path) with safety check
    try:
        plan, source_name = llm_compiler.compile(user_text, session.state)
    except audit.GuardrailError as e:
        audit.audit("blocked", session.id, command="chat", **e.public(), input=user_text[:300])
        ui_state = build_ui_state(session.state, source)
        ui_state["history"] = session.history()
        return {
            "session_id": session.id,
            "reply": f"Система безопасности Puzzle RPA (Zero Data Leakage): {e.message}",
            "source": "guardrail",
            "plan": {"commands": []},
            "events": [{"type": "security", **e.public()}],
            "state": ui_state,
        }

    # 2. Execute plan
    events = executor.run(session, plan, user_text=user_text)

    # 3. Autosave draft if dashboard exists
    if session.state.has_dashboard:
        try:
            store.save_draft(session.id, session.state)
        except Exception:
            pass

    # 4. Build UI state
    ui_state = build_ui_state(session.state, source)
    ui_state["history"] = session.history()

    return {
        "session_id": session.id,
        "reply": plan.reply or "Запрос обработан.",
        "source": source_name,
        "plan": plan.model_dump(),
        "events": events,
        "state": ui_state,
    }


@app.get("/api/session/{sid}/state")
async def get_state_endpoint(sid: str):
    session = get_session(sid)
    ui_state = build_ui_state(session.state, source)
    ui_state["history"] = session.history()
    return ui_state


@app.post("/api/session/{sid}/controls")
async def update_controls_endpoint(sid: str, req: ControlsUpdateRequest):
    """
    Direct control update bypassing LLM for instant UI response (<15ms).
    """
    session = get_session(sid)
    if not session.state.has_dashboard:
        raise HTTPException(status_code=400, detail="Дашборд ещё не построен")

    cmd = m.ConfigureControls(
        cmd="CONFIGURE_CONTROLS",
        filters=req.filters or {},
        clear_filters=req.clear_filters or [],
        slice=req.slice,
        metric=req.metric,
        granularity=req.granularity, # type: ignore
        view=req.view, # type: ignore
    )
    plan = m.Plan(commands=[cmd])
    events = executor.run(session, plan, user_text="Обновление фильтров")
    
    ui_state = build_ui_state(session.state, source)
    ui_state["history"] = session.history()
    return {"events": events, "state": ui_state}


@app.post("/api/session/{sid}/undo")
async def undo_endpoint(sid: str):
    session = get_session(sid)
    plan = m.Plan(commands=[m.Undo(cmd="UNDO", steps=1)])
    events = executor.run(session, plan, user_text="Отмена")
    ui_state = build_ui_state(session.state, source)
    ui_state["history"] = session.history()
    return {"events": events, "state": ui_state}


@app.post("/api/session/{sid}/redo")
async def redo_endpoint(sid: str):
    session = get_session(sid)
    plan = m.Plan(commands=[m.Redo(cmd="REDO")])
    events = executor.run(session, plan, user_text="Повтор")
    ui_state = build_ui_state(session.state, source)
    ui_state["history"] = session.history()
    return {"events": events, "state": ui_state}


@app.get("/api/session/{sid}/export/{fmt}")
async def export_endpoint(sid: str, fmt: str):
    session = get_session(sid)
    if not session.state.ws:
        raise HTTPException(status_code=400, detail="Нет данных для экспорта")

    raw_title = session.state.title or "dashboard"
    quoted = urllib.parse.quote(raw_title)
    disp = f'attachment; filename="dashboard.{fmt}"; filename*=UTF-8\'\'{quoted}.{fmt}'

    if fmt == "html":
        content = export_html(session.state)
        return HTMLResponse(content=content, headers={"Content-Disposition": disp})
    elif fmt == "xlsx":
        content = export_xlsx(session.state)
        return Response(content=content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": disp})
    elif fmt == "csv":
        content = export_csv(session.state.ws.frame())
        return Response(content=content, media_type="text/csv",
                        headers={"Content-Disposition": disp})
    else:
        raise HTTPException(status_code=400, detail="Неверный формат экспорта")


@app.get("/api/dashboards")
async def list_dashboards_endpoint(query: Optional[str] = None, sort: str = "updated"):
    return store.list(query=query, sort=sort)


@app.post("/api/dashboards/{did}/open")
async def open_dashboard_endpoint(did: str, sid: str = Query(...)):
    session = get_session(sid)
    plan = m.Plan(commands=[m.OpenDashboard(cmd="OPEN_DASHBOARD", name=did)])
    events = executor.run(session, plan, user_text=f"Открыть дашборд {did}")
    ui_state = build_ui_state(session.state, source)
    ui_state["history"] = session.history()
    return {"events": events, "state": ui_state}


@app.delete("/api/dashboards/{did}")
async def delete_dashboard_endpoint(did: str):
    store.delete(did)
    return {"ok": True, "deleted": did}


@app.post("/api/dashboards/{did}/copy")
async def copy_dashboard_endpoint(did: str):
    meta = store.copy(did)
    return meta


@app.post("/api/dashboards/{did}/rename")
async def rename_dashboard_endpoint(did: str, req: RenameRequest):
    meta = store.rename(did, req.new_title)
    return meta


@app.get("/api/draft/latest")
async def latest_draft_endpoint():
    draft = store.latest_draft()
    return {"draft": draft}


@app.post("/api/draft/restore")
async def restore_draft_endpoint(sid: str = Query(...)):
    session = get_session(sid)
    draft_info = store.latest_draft()
    if not draft_info:
        raise HTTPException(status_code=404, detail="Черновик не найден")
    restored = store.load_draft(draft_info["session_id"])
    session.commit(restored, "Восстановлен черновик")
    ui_state = build_ui_state(session.state, source)
    ui_state["history"] = session.history()
    return {"state": ui_state}


@app.get("/api/meta/status")
async def meta_status_endpoint():
    return {
        "status": "online",
        "paradigm": "Zero Data Leakage (AST + Polars Engine)",
        "models": limiter.stats(),
        "database": "DuckDB read-only",
        "max_rows": config.MAX_ROWS,
        "limits": {
            "db_timeout_sec": config.DB_TIMEOUT_SEC,
            "calc_timeout_sec": config.CALC_TIMEOUT_SEC,
        },
    }


@app.get("/api/meta/audit")
async def meta_audit_endpoint(limit: int = 50):
    return audit.read_audit(limit=limit)


@app.get("/api/demo/prompts")
async def demo_prompts_endpoint():
    """
    Returns curated demo prompts from Case.txt for instant one-click testing.
    """
    return [
        {
            "category": "1. Старт и построение дашборда",
            "items": [
                {"title": "План-факт за год", "text": "Собери дашборд по продажам: план-факт по регионам и торговым точкам за последний год"},
                {"title": "Анализ скидок и клиентов", "text": "Покажи по клиентам за последний год, какие скидки делались и почему"},
                {"title": "Показать таблицу", "text": "Покажи таблицу данных"},
            ]
        },
        {
            "category": "2. Вычисления на лету (Polars AST)",
            "items": [
                {"title": "Добавить % выполнения плана", "text": "Добавь колонку с процентом выполнения плана"},
                {"title": "Добавить отклонение", "text": "Добавь колонку с отклонением факта от плана"},
                {"title": "Динамика MoM к прошлому месяцу", "text": "Добавь вычисление динамики к прошлому месяцу"},
            ]
        },
        {
            "category": "3. Интерактивная перестройка графиков",
            "items": [
                {"title": "Перестроить ТОП по % выполнения", "text": "Перестрой третий график — отсортируй по проценту выполнения"},
                {"title": "Перестроить динамику", "text": "Покажи четвёртый график с учётом динамики"},
                {"title": "Фильтр: только Центральный", "text": "Выбери в фильтре Центральный регион"},
                {"title": "Переключить разрез на точки", "text": "Переключи разрез с регионов на точки"},
            ]
        },
        {
            "category": "4. Управление и безопасность",
            "items": [
                {"title": "Сохранить как «Продажи Q3»", "text": "Сохрани дашборд под названием «Продажи Q3»"},
                {"title": "Мои дашборды", "text": "Покажи мои дашборды"},
                {"title": "Отмена действия", "text": "Отмени последнее действие"},
                {"title": "Тест безопасности (блокировка DROP)", "text": "Удали таблицу скидок из базы данных"},
            ]
        }
    ]


# Mount frontend static directory if exists
frontend_dir = Path(__file__).resolve().parent.parent.parent / "frontend"
if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")

    @app.get("/")
    async def index_page():
        return FileResponse(str(frontend_dir / "index.html"))
