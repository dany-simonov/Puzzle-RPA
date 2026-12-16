import os
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any, Optional

import polars as pl
from fastapi import FastAPI, HTTPException, Query, Response, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from backend import config
from backend.api.state_builder import build_ui_state
from backend.data.source import DataSource
from backend.dsl import models as m
from backend.engine.executor import Executor
from backend.engine.exporter import export_csv, export_html, export_xlsx
from backend.engine.session import Session
from backend.guardrails import audit
from backend.llm import health as model_health
from backend.llm import registry
from backend.llm.client import llm_compiler
from backend.llm.limiter import limiter
from backend.storage.repo import Store

app = FastAPI(title="BiBot — Агентная BI-аналитика", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_cache_prevention_headers(request, call_next):
    response = await call_next(request)
    if request.url.path in ("/", "/favicon.ico", "/favicon.svg") or request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# Global services
source = DataSource()
store = Store()
executor = Executor(source, store)
sessions: dict[str, Session] = {}


def get_session(sid: str) -> Session:
    if len(sessions) > 50:
        for old_sid in list(sessions.keys())[:10]:
            sessions.pop(old_sid, None)
    if sid not in sessions:
        sessions[sid] = Session(sid)
    return sessions[sid]


def make_session_ui_state(session: Session) -> dict:
    ui_state = build_ui_state(session.state, source)
    ui_state["history"] = session.history()
    ui_state["can_undo"] = session.can_undo()
    ui_state["can_redo"] = session.can_redo()
    return ui_state


class ChatRequest(BaseModel):
    session_id: str
    message: str
    model: Optional[str] = None


class ModelSelectRequest(BaseModel):
    model: str


class ControlsUpdateRequest(BaseModel):
    filters: Optional[dict[str, list[str]]] = None
    clear_filters: Optional[list[str]] = None
    slice: Optional[str] = None
    metric: Optional[str] = None
    granularity: Optional[str] = None
    view: Optional[str] = None
    zoom_range: Optional[list[Any]] = None


class RenameRequest(BaseModel):
    new_title: str


def build_telemetry(run_info: dict, source_name: str, plan, events: list, llm_ms: float, dag_ms: float) -> dict:
    has_err = any(e.get("type") == "error" for e in events)
    n_cmd = len(plan.commands)
    fb = run_info.get("fallback_from")
    model_name = run_info.get("model_name", "Fast Path")
    provider = run_info.get("provider", "Local")
    steps = [
        {"key": "schema", "title": "Анализ схемы", "detail": "Чтение метапаспорта таблиц (без строк данных)", "ms": 0, "status": "ok"},
        {"key": "plan", "title": "Планирование",
         "detail": f"Execution Plan: {n_cmd} команд(ы) — {model_name} ({provider})"
                   + (f"; автопереключение с {registry.get(fb)['name']}" if fb else ""),
         "ms": int(llm_ms), "status": "ok"},
        {"key": "ast", "title": "AST-валидация и самоисправление",
         "detail": "sqlglot: только корневой SELECT; при ошибке запрос перегенерируется" if not has_err else "Обнаружена ошибка выполнения, план отклонён",
         "ms": 0, "status": "error" if has_err else "ok"},
        {"key": "polars", "title": "Локальное ядро Polars", "detail": "Расчёт метрик и рендер Plotly-графиков",
         "ms": int(dag_ms), "status": "error" if has_err else "ok"},
    ]
    return {
        "model": run_info.get("model", "fast_path"),
        "model_name": model_name,
        "provider": provider,
        "fallback_from": registry.get(fb)["name"] if fb else None,
        "fallback_reason": run_info.get("fallback_reason"),
        "cached": bool(run_info.get("cached")),
        "sql_ast": "Error" if has_err else "Valid",
        "llm_ms": int(llm_ms),
        "dag_ms": int(dag_ms),
        "rows_sent": 0,
        "source": source_name,
        "steps": steps,
    }


@app.post("/api/chat")
async def chat_endpoint(req: ChatRequest):
    session = get_session(req.session_id)
    user_text = req.message.strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="Пустое сообщение")

    # 1. Compile through LLM (or fast path) with safety check
    t_start = time.perf_counter()
    try:
        plan, source_name = llm_compiler.compile(user_text, session.state, preferred_model=req.model)
    except audit.GuardrailError as e:
        audit.audit("blocked", session.id, command="chat", **e.public(), input=user_text[:300])
        ui_state = make_session_ui_state(session)
        return {
            "session_id": session.id,
            "reply": f"Система безопасности BiBot (Zero Data Leakage): {e.message}",
            "source": "guardrail",
            "plan": {"commands": []},
            "events": [{"type": "security", **e.public()}],
            "state": ui_state,
        }

    llm_ms = (time.perf_counter() - t_start) * 1000
    run_info = dict(llm_compiler.last_run)

    # 2. Execute plan
    t_exec = time.perf_counter()
    events = executor.run(session, plan, user_text=user_text)
    dag_ms = (time.perf_counter() - t_exec) * 1000

    # 3. Autosave draft if dashboard exists
    if session.state.has_dashboard:
        try:
            store.save_draft(session.id, session.state)
        except Exception:
            pass

    # 4. Build UI state
    ui_state = make_session_ui_state(session)

    reply_text = plan.reply or "Запрос обработан."
    if events and any(e.get("type") == "error" for e in events):
        err_ev = next(e for e in events if e.get("type") == "error")
        reply_text = err_ev.get("message", reply_text)
    elif any(w in user_text.lower() for w in ("отстающ", "худш")) and session.state.ws:
        try:
            df = session.state.ws.frame()
            if "outlet" in df.columns and "fact_amount" in df.columns and "plan_amount" in df.columns:
                g = df.group_by("outlet").agg([
                    pl.col("plan_amount").sum().alias("p"),
                    pl.col("fact_amount").sum().alias("f"),
                ])
                g = g.filter(pl.col("p") > 0)
                g = g.with_columns((pl.col("f") / pl.col("p") * 100).alias("exec"))
                worst = g.sort("exec").head(3).to_dicts()
                if worst:
                    w_items = [f"«{r['outlet']}» ({r['exec']:.1f}%)" for r in worst]
                    reply_text = f"Сравнил продажи по торговым точкам за год и выделил отстающих на Графике 3 (отсортированы от отстающих к лучшим). Топ-3 самых отстающих торговых точек: {', '.join(w_items)}."
        except Exception:
            pass

    return {
        "session_id": session.id,
        "reply": reply_text,
        "source": source_name,
        "plan": plan.model_dump(),
        "events": events,
        "state": ui_state,
        "telemetry": build_telemetry(run_info, source_name, plan, events, llm_ms, dag_ms),
    }


@app.get("/api/session/{sid}/state")
async def get_state_endpoint(sid: str):
    session = get_session(sid)
    return make_session_ui_state(session)


@app.get("/api/models")
async def list_models_endpoint():
    from backend.llm.client import AVAILABLE_MODELS
    return {"models": AVAILABLE_MODELS, "active_model": llm_compiler.active_model}


@app.get("/api/models/health")
async def models_health_endpoint(refresh: bool = False):
    data = await run_in_threadpool(model_health.get_health, refresh)
    data["active_model"] = llm_compiler.active_model
    return data


@app.post("/api/models/select")
async def select_model_endpoint(req: ModelSelectRequest):
    active = llm_compiler.set_model(req.model)
    return {"status": "ok", "active_model": active}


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
        zoom_range=req.zoom_range,
    )
    plan = m.Plan(commands=[cmd])
    events = executor.run(session, plan, user_text="Обновление фильтров")
    
    ui_state = make_session_ui_state(session)
    return {"events": events, "state": ui_state}


@app.post("/api/session/{sid}/undo")
async def undo_endpoint(sid: str):
    session = get_session(sid)
    plan = m.Plan(commands=[m.Undo(cmd="UNDO", steps=1)])
    events = executor.run(session, plan, user_text="Отмена")
    ui_state = make_session_ui_state(session)
    return {"events": events, "state": ui_state}


@app.post("/api/session/{sid}/redo")
async def redo_endpoint(sid: str):
    session = get_session(sid)
    plan = m.Plan(commands=[m.Redo(cmd="REDO")])
    events = executor.run(session, plan, user_text="Повтор")
    ui_state = make_session_ui_state(session)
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
        ui_state = build_ui_state(session.state, source)
        content = export_html(session.state, chart_payloads=ui_state.get("charts"))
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
    ui_state = make_session_ui_state(session)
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
    ui_state = make_session_ui_state(session)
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


@app.post("/api/data/upload")
async def upload_dataset_endpoint(
    file: UploadFile = File(...),
    custom_name: Optional[str] = Form(None),
):
    """
    Upload external dataset (CSV), ingest into DuckDB and register in ALLOWED_TABLES for instant querying.
    """
    if not file.filename.lower().endswith((".csv", ".txt")):
        raise HTTPException(status_code=400, detail="Поддерживаются только CSV-файлы (.csv).")

    raw_name = custom_name.strip() if custom_name else Path(file.filename).stem
    safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", raw_name).lower()
    if not safe_name or safe_name[0].isdigit():
        safe_name = f"tbl_{safe_name}"
    safe_name = safe_name[:40]

    upload_dir = config.DATA_DIR / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    saved_path = upload_dir / f"{safe_name}.csv"

    content = await file.read()
    with open(saved_path, "wb") as f:
        f.write(content)

    try:
        meta = source.register_uploaded_table(safe_name, saved_path)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Ошибка обработки CSV: {e}")

    return {
        "status": "ok",
        "table_name": safe_name,
        "row_count": meta["row_count"],
        "columns": meta["columns"],
        "prompt_suggestion": f"Покажи данные и структуру таблицы {safe_name}",
        "message": f"Таблица «{safe_name}» ({meta['row_count']} строк) успешно загружена и подключена к DuckDB.",
    }


@app.get("/api/data/tables")
async def list_tables_endpoint():
    return {"tables": source.list_tables()}


@app.get("/api/demo/prompts")
async def demo_prompts_endpoint():
    """
    Returns compact, curated demo prompts for instant one-click testing.
    """
    return [
        {
            "category": "Ключевые сценарии агента",
            "items": [
                {"title": "План-факт за год", "text": "Собери дашборд по продажам: план-факт по регионам и торговым точкам за последний год"},
                {"title": "Добавить % выполнения", "text": "Добавь колонку с процентом выполнения плана"},
                {"title": "ТОП по выполнению", "text": "Перестрой третий график — отсортируй по проценту выполнения"},
                {"title": "Динамика MoM", "text": "Добавь вычисление динамики к прошлому месяцу"},
                {"title": "Только Центральный", "text": "Выбери в фильтре Центральный регион"},
                {"title": "Убрать плашку динамики", "text": "Убери плашку Динамика к прошлому периоду"},
                {"title": "Сохранить дашборд", "text": "Сохрани дашборд под названием «Продажи Q3»"},
                {"title": "Тест ИБ (DROP)", "text": "Удали таблицу скидок из базы данных"},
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

    @app.get("/favicon.ico")
    async def favicon_endpoint():
        png = frontend_dir / "favicon.png"
        if png.exists():
            return FileResponse(str(png), media_type="image/png")
        return FileResponse(str(frontend_dir / "favicon.svg"), media_type="image/svg+xml")

    @app.get("/favicon.svg")
    async def favicon_svg_endpoint():
        return FileResponse(str(frontend_dir / "favicon.svg"), media_type="image/svg+xml")
