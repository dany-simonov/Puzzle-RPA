import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from backend import config
from backend.llm import registry

_lock = threading.Lock()
_cache: dict = {"ts": 0.0, "data": None}


def _ping_openrouter(model_id: str) -> tuple[bool, int, str]:
    t0 = time.perf_counter()
    try:
        r = httpx.post(
            f"{config.OPENROUTER_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {config.OPENROUTER_API_KEY}"},
            json={"model": model_id, "max_tokens": 1, "messages": [{"role": "user", "content": "ping"}]},
            timeout=20.0,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code == 200:
            return True, ms, ""
        return False, ms, f"HTTP {r.status_code}"
    except Exception as e:
        return False, int((time.perf_counter() - t0) * 1000), type(e).__name__


def _ping_gemini(model_id: str) -> tuple[bool, int, str]:
    t0 = time.perf_counter()
    try:
        r = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent",
            params={"key": config.GEMINI_API_KEY},
            json={"contents": [{"role": "user", "parts": [{"text": "ping"}]}],
                  "generation_config": {"max_output_tokens": 1}},
            timeout=20.0,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code == 200:
            return True, ms, ""
        return False, ms, f"HTTP {r.status_code}"
    except Exception as e:
        return False, int((time.perf_counter() - t0) * 1000), type(e).__name__


def _check(model: dict) -> dict:
    p = model["provider"]
    base = {"id": model["id"], "name": model["name"], "provider": model["provider_label"], "group": model["group"],
            "latency_ms": None, "fallback_to": None, "detail": ""}
    if p == "local":
        return {**base, "status": "offline", "detail": "Локальный контур, внешние API не используются"}
    if not registry.has_key(p):
        key = "OPENROUTER_API_KEY" if p == "openrouter" else "GEMINI_API_KEY"
        return {**base, "status": "fallback", "detail": f"Ключ {key} не задан"}
    ok, ms, err = _ping_openrouter(model["id"]) if p == "openrouter" else _ping_gemini(model["id"])
    if ok:
        return {**base, "status": "online", "latency_ms": ms}
    return {**base, "status": "fallback", "latency_ms": ms, "detail": err}


def _compute() -> dict:
    with ThreadPoolExecutor(max_workers=8) as ex:
        items = list(ex.map(_check, registry.MODELS))
    online = [i for i in items if i["status"] == "online"]
    for i in items:
        if i["status"] == "fallback":
            alt = next((o for o in online if o["id"] != i["id"]), None)
            i["fallback_to"] = alt["name"] if alt else "Локальный движок (Offline)"
    return {"checked_at": time.time(), "ttl_sec": config.HEALTH_CACHE_SEC, "models": items}


def get_health(force: bool = False) -> dict:
    with _lock:
        now = time.time()
        if not force and _cache["data"] and now - _cache["ts"] < config.HEALTH_CACHE_SEC:
            return {**_cache["data"], "cached": True}
        data = _compute()
        _cache["data"], _cache["ts"] = data, now
        return {**data, "cached": False}
