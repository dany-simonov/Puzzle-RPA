from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone

import polars as pl

from backend import config
from backend.engine.registry import DIMS, MEASURES
from backend.engine.session import State, state_from_json, state_to_json

DB_PATH = config.STORAGE_DIR / "dashboards.sqlite"
SNAP_DIR = config.STORAGE_DIR / "snapshots"

SCHEMA = """
CREATE TABLE IF NOT EXISTS dashboards (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, query TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, version INTEGER NOT NULL,
    state_json TEXT NOT NULL, data_key TEXT NOT NULL, search_blob TEXT NOT NULL, kpi_snapshot TEXT
);
CREATE TABLE IF NOT EXISTS dashboard_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, dashboard_id TEXT NOT NULL, version INTEGER NOT NULL,
    created_at TEXT NOT NULL, title TEXT NOT NULL, state_json TEXT NOT NULL, data_key TEXT NOT NULL, note TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
    session_id TEXT PRIMARY KEY, owner TEXT NOT NULL, updated_at TEXT NOT NULL,
    state_json TEXT NOT NULL, data_key TEXT NOT NULL
);
"""

STOP = {"про", "для", "что", "как", "мой", "моё", "мои", "дашборд", "дашборды", "найди", "покажи", "отчет", "отчёт"}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def stem(word: str) -> str:
    return word[:5] if len(word) > 5 else word


def tokens(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-zа-яё0-9]+", text.lower()) if w not in STOP and len(w) > 2]


def data_key_of(df: pl.DataFrame) -> str:
    h = hashlib.sha1()
    h.update(str(df.schema).encode())
    h.update(str(df.height).encode())
    h.update(str(df.hash_rows(seed=1).sum()).encode())
    return h.hexdigest()[:20]


class Store:
    def __init__(self, db_path=DB_PATH, snap_dir=SNAP_DIR):
        self.db_path = db_path
        self.snap_dir = snap_dir
        self.snap_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self):
        c = sqlite3.connect(self.db_path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    def _write_snapshot(self, df: pl.DataFrame, base_cols: list[str]) -> str:
        key = data_key_of(df.select(base_cols))
        path = self.snap_dir / f"{key}.parquet"
        if not path.exists():
            df.select(base_cols).write_parquet(path, compression="zstd")
        return key

    def _read_snapshot(self, key: str) -> pl.DataFrame:
        return pl.read_parquet(self.snap_dir / f"{key}.parquet")

    def _blob(self, state: State) -> str:
        parts = [state.title, state.query]
        if state.ws:
            for c in state.ws.base_columns:
                label = DIMS[c].label if c in DIMS else (MEASURES[c].label if c in MEASURES else str(c))
                parts.append(label)
                parts.append(c)
            for c in state.ws.calc:
                parts += [c.label, c.name]
        return " ".join(parts).lower()

    def _meta(self, r) -> dict:
        st = json.loads(r["state_json"])
        return {
            "id": r["id"], "title": r["title"], "query": r["query"], "created_at": r["created_at"],
            "updated_at": r["updated_at"], "version": r["version"], "rows": st.get("row_count", 0),
            "calc_count": len(st.get("calc", [])), "kpis": json.loads(r["kpi_snapshot"] or "[]"),
        }

    def unique_title(self, title: str, owner: str, exclude_id: str | None = None) -> str:
        with self._conn() as c:
            names = {r["title"].lower() for r in c.execute("SELECT title FROM dashboards WHERE owner=? AND id<>?", (owner, exclude_id or ""))}
        if title.lower() not in names:
            return title
        i = 2
        while f"{title} ({i})".lower() in names:
            i += 1
        return f"{title} ({i})"

    def save(self, state: State, owner: str = "demo", title: str | None = None, as_new: bool = False, kpi_snapshot: list | None = None, note: str = "") -> dict:
        title = (title or state.title or "Без названия").strip()
        with self._lock, self._conn() as c:
            key = self._write_snapshot(state.ws.base, state.ws.base_columns)
            blob = self._blob(state.edit(title=title))
            st = state_to_json(state.edit(title=title))
            st["kpi_snapshot"] = kpi_snapshot or []
            ts = now()
            existing = None
            if state.dashboard_id and not as_new:
                existing = c.execute("SELECT * FROM dashboards WHERE id=?", (state.dashboard_id,)).fetchone()
            if existing:
                did, version = existing["id"], existing["version"] + 1
                title = self.unique_title(title, owner, did)
                c.execute(
                    "UPDATE dashboards SET title=?, query=?, updated_at=?, version=?, state_json=?, data_key=?, search_blob=?, kpi_snapshot=? WHERE id=?",
                    (title, state.query, ts, version, json.dumps(st, ensure_ascii=False), key, blob, json.dumps(kpi_snapshot or [], ensure_ascii=False), did),
                )
            else:
                did, version = uuid.uuid4().hex[:10], 1
                title = self.unique_title(title, owner)
                c.execute(
                    "INSERT INTO dashboards VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (did, owner, title, state.query, ts, ts, version, json.dumps(st, ensure_ascii=False), key, blob, json.dumps(kpi_snapshot or [], ensure_ascii=False)),
                )
            c.execute(
                "INSERT INTO dashboard_versions (dashboard_id, version, created_at, title, state_json, data_key, note) VALUES (?,?,?,?,?,?,?)",
                (did, version, ts, title, json.dumps(st, ensure_ascii=False), key, note),
            )
            row = c.execute("SELECT * FROM dashboards WHERE id=?", (did,)).fetchone()
            return self._meta(row)

    def list(self, owner: str = "demo", query: str | None = None, sort: str = "updated") -> list[dict]:
        order = {"updated": "updated_at DESC", "created": "created_at DESC", "name": "title COLLATE NOCASE ASC"}.get(sort, "updated_at DESC")
        with self._conn() as c:
            rows = c.execute(f"SELECT * FROM dashboards WHERE owner=? ORDER BY {order}", (owner,)).fetchall()
        toks = tokens(query or "")
        out = []
        for r in rows:
            if toks and not all(t in r["search_blob"] for t in toks):
                continue
            out.append(self._meta(r))
        return out

    def get(self, did: str) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM dashboards WHERE id=?", (did,)).fetchone()
        return self._meta(r) if r else None

    def find(self, name: str, owner: str = "demo") -> list[dict]:
        clean = (name or "").strip().strip("«»\"' ")
        by_id = self.get(clean)
        if by_id:
            return [by_id]
        items = self.list(owner)
        low = clean.lower()
        exact = [i for i in items if i["title"].lower() == low or i["id"].lower() == low]
        if exact:
            return exact
        part = [i for i in items if low in i["title"].lower()]
        if part:
            return part
        toks = tokens(clean)
        return [i for i in self.list(owner, clean)] if toks else []

    def load(self, did: str, version: int | None = None) -> State:
        with self._conn() as c:
            if version is None:
                r = c.execute("SELECT state_json, data_key FROM dashboards WHERE id=?", (did,)).fetchone()
            else:
                r = c.execute("SELECT state_json, data_key FROM dashboard_versions WHERE dashboard_id=? AND version=?", (did, version)).fetchone()
        if not r:
            raise KeyError(did)
        return state_from_json(json.loads(r["state_json"]), self._read_snapshot(r["data_key"]), dashboard_id=did)

    def versions(self, did: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT version, created_at, title, note FROM dashboard_versions WHERE dashboard_id=? ORDER BY version DESC", (did,)).fetchall()
        return [dict(r) for r in rows]

    def rename(self, did: str, new_title: str, owner: str = "demo") -> dict:
        with self._lock, self._conn() as c:
            title = self.unique_title(new_title.strip(), owner, did)
            r = c.execute("SELECT state_json FROM dashboards WHERE id=?", (did,)).fetchone()
            st = json.loads(r["state_json"])
            st["title"] = title
            c.execute("UPDATE dashboards SET title=?, state_json=?, updated_at=? WHERE id=?", (title, json.dumps(st, ensure_ascii=False), now(), did))
            row = c.execute("SELECT * FROM dashboards WHERE id=?", (did,)).fetchone()
        return self._meta(row)

    def delete(self, did: str) -> None:
        with self._lock, self._conn() as c:
            c.execute("DELETE FROM dashboards WHERE id=?", (did,))
            c.execute("DELETE FROM dashboard_versions WHERE dashboard_id=?", (did,))
            self._gc(c)

    def copy(self, did: str, new_title: str | None = None, owner: str = "demo") -> dict:
        with self._lock, self._conn() as c:
            r = c.execute("SELECT * FROM dashboards WHERE id=?", (did,)).fetchone()
            if not r:
                raise KeyError(did)
            title = self.unique_title((new_title or f"{r['title']} (копия)").strip(), owner)
            st = json.loads(r["state_json"])
            st["title"] = title
            new_id, ts = uuid.uuid4().hex[:10], now()
            c.execute(
                "INSERT INTO dashboards VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (new_id, owner, title, r["query"], ts, ts, 1, json.dumps(st, ensure_ascii=False), r["data_key"], r["search_blob"], r["kpi_snapshot"]),
            )
            c.execute(
                "INSERT INTO dashboard_versions (dashboard_id, version, created_at, title, state_json, data_key, note) VALUES (?,?,?,?,?,?,?)",
                (new_id, 1, ts, title, json.dumps(st, ensure_ascii=False), r["data_key"], f"Копия {r['title']}"),
            )
            row = c.execute("SELECT * FROM dashboards WHERE id=?", (new_id,)).fetchone()
        return self._meta(row)

    def _gc(self, c) -> None:
        used = {r[0] for r in c.execute("SELECT data_key FROM dashboards UNION SELECT data_key FROM dashboard_versions UNION SELECT data_key FROM drafts")}
        for p in self.snap_dir.glob("*.parquet"):
            if p.stem not in used:
                p.unlink(missing_ok=True)

    def save_draft(self, session_id: str, state: State, owner: str = "demo") -> None:
        if not state.ws or not state.has_dashboard:
            return
        with self._lock, self._conn() as c:
            key = self._write_snapshot(state.ws.base, state.ws.base_columns)
            c.execute(
                "INSERT OR REPLACE INTO drafts VALUES (?,?,?,?,?)",
                (session_id, owner, now(), json.dumps(state_to_json(state), ensure_ascii=False), key),
            )

    def latest_draft(self, owner: str = "demo") -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM drafts WHERE owner=? ORDER BY updated_at DESC LIMIT 1", (owner,)).fetchone()
        if not r:
            return None
        st = json.loads(r["state_json"])
        return {"session_id": r["session_id"], "updated_at": r["updated_at"], "title": st.get("title") or "Черновик", "query": st.get("query", "")}

    def load_draft(self, session_id: str) -> State:
        with self._conn() as c:
            r = c.execute("SELECT * FROM drafts WHERE session_id=?", (session_id,)).fetchone()
        if not r:
            raise KeyError(session_id)
        s = state_from_json(json.loads(r["state_json"]), self._read_snapshot(r["data_key"]))
        return s.edit(label="Восстановлен черновик")

    def drop_draft(self, session_id: str) -> None:
        with self._lock, self._conn() as c:
            c.execute("DELETE FROM drafts WHERE session_id=?", (session_id,))
