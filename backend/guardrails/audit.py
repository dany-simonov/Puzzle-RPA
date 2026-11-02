import json
import threading
from datetime import datetime, timezone

from backend import config

AUDIT_PATH = config.STORAGE_DIR / "audit.jsonl"
_lock = threading.Lock()


class GuardrailError(Exception):
    def __init__(self, code: str, message: str, level: int, rule: str = ""):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.level = level
        self.rule = rule

    def public(self) -> dict:
        return {"code": self.code, "message": self.message, "level": self.level, "rule": self.rule}


def audit(event: str, session_id: str = "", **fields) -> dict:
    rec = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "event": event,
        "session_id": session_id,
        **fields,
    }
    with _lock:
        with open(AUDIT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_audit(limit: int = 50) -> list[dict]:
    if not AUDIT_PATH.exists():
        return []
    with _lock:
        lines = AUDIT_PATH.read_text(encoding="utf-8").splitlines()
    return [json.loads(x) for x in lines[-limit:]][::-1]
