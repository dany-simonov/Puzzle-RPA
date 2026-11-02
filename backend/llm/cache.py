import hashlib
import json
import sqlite3
import threading

from backend import config

CACHE_DB = config.STORAGE_DIR / "llm_cache.sqlite"
_lock = threading.Lock()


class LLMCache:
    def __init__(self, db_path=CACHE_DB):
        self.db_path = db_path
        with self._conn() as c:
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS cache (
                    key TEXT PRIMARY KEY,
                    prompt_hash TEXT NOT NULL,
                    model TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    def _conn(self):
        return sqlite3.connect(self.db_path, timeout=5)

    @staticmethod
    def hash_key(user_text: str, state_desc: dict, model: str) -> str:
        h = hashlib.sha256()
        h.update(user_text.strip().lower().encode("utf-8"))
        h.update(json.dumps(state_desc, sort_keys=True).encode("utf-8"))
        h.update(model.encode("utf-8"))
        return h.hexdigest()

    def get(self, user_text: str, state_desc: dict, model: str) -> dict | None:
        if not config.LLM_CACHE_ENABLED:
            return None
        key = self.hash_key(user_text, state_desc, model)
        with _lock, self._conn() as c:
            row = c.execute("SELECT response_json FROM cache WHERE key = ?", (key,)).fetchone()
            if row:
                try:
                    return json.loads(row[0])
                except Exception:
                    return None
        return None

    def set(self, user_text: str, state_desc: dict, model: str, response: dict):
        if not config.LLM_CACHE_ENABLED:
            return
        key = self.hash_key(user_text, state_desc, model)
        prompt_hash = hashlib.sha256(user_text.encode("utf-8")).hexdigest()[:16]
        with _lock, self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO cache (key, prompt_hash, model, response_json) VALUES (?, ?, ?, ?)",
                (key, prompt_hash, model, json.dumps(response, ensure_ascii=False)),
            )


cache = LLMCache()
