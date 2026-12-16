import json
import threading
import time
from collections import deque
from datetime import datetime, timezone

from backend import config

LIMITS = {
    "gemini-3.5-flash": {"rpm": 10, "rpd": 250},
    "gemini-3.5-flash-lite": {"rpm": 15, "rpd": 1000},
    "deepseek/deepseek-chat": {"rpm": 30, "rpd": 2000},
    "deepseek/deepseek-r1-0528": {"rpm": 20, "rpd": 1000},
    "qwen/qwen-2.5-72b-instruct": {"rpm": 30, "rpd": 2000},
    "z-ai/glm-4.6": {"rpm": 30, "rpd": 2000},
    "default": {"rpm": 10, "rpd": 100},
}

USAGE_FILE = config.STORAGE_DIR / "llm_usage.json"
_lock = threading.Lock()


class RateLimiter:
    def __init__(self, usage_file=USAGE_FILE):
        self.usage_file = usage_file
        self._minute_calls: dict[str, deque[float]] = {}
        self._daily_calls: dict[str, int] = {}
        self._current_day: str = self._today()
        self._load()

    @staticmethod
    def _today() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _load(self):
        with _lock:
            if self.usage_file.exists():
                try:
                    data = json.loads(self.usage_file.read_text(encoding="utf-8"))
                    if data.get("date") == self._current_day:
                        self._daily_calls = data.get("counts", {})
                except Exception:
                    self._daily_calls = {}

    def _save(self):
        try:
            data = {"date": self._current_day, "counts": self._daily_calls}
            self.usage_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _rollover(self):
        today = self._today()
        if today != self._current_day:
            self._current_day = today
            self._daily_calls = {}
            self._save()

    def can_call(self, model: str) -> bool:
        self._rollover()
        now = time.time()
        limits = LIMITS.get(model, LIMITS["default"])
        with _lock:
            if model not in self._minute_calls:
                self._minute_calls[model] = deque()
            q = self._minute_calls[model]
            while q and q[0] < now - 60.0:
                q.popleft()
            if len(q) >= limits["rpm"]:
                return False
            day_cnt = self._daily_calls.get(model, 0)
            if day_cnt >= limits["rpd"]:
                return False
            return True

    def record_call(self, model: str):
        self._rollover()
        now = time.time()
        with _lock:
            if model not in self._minute_calls:
                self._minute_calls[model] = deque()
            self._minute_calls[model].append(now)
            self._daily_calls[model] = self._daily_calls.get(model, 0) + 1
            self._save()

    def stats(self) -> dict:
        self._rollover()
        now = time.time()
        with _lock:
            out = {}
            for m, lim in LIMITS.items():
                if m == "default":
                    continue
                q = self._minute_calls.get(m, deque())
                recent_rpm = sum(1 for t in q if t >= now - 60.0)
                rpd_used = self._daily_calls.get(m, 0)
                out[m] = {
                    "rpm_used": recent_rpm,
                    "rpm_limit": lim["rpm"],
                    "rpd_used": rpd_used,
                    "rpd_limit": lim["rpd"],
                    "available": recent_rpm < lim["rpm"] and rpd_used < lim["rpd"],
                }
            return out


limiter = RateLimiter()
