import json
import logging
import re
import time
from typing import Tuple

import httpx
from openai import OpenAI

from backend import config
from backend.llm import registry
from backend.dsl import models as m
from backend.engine.session import State
from backend.guardrails.keyword_scanner import scan_user_text
from backend.llm.cache import cache
from backend.llm.limiter import limiter
from backend.llm.mock_compiler import compile_mock
from backend.llm.prompts import SYSTEM_PROMPT, build_state_descriptor, fast_path

logger = logging.getLogger(__name__)

GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def clean_json_response(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\n", "", raw)
        raw = re.sub(r"\n```$", "", raw).strip()
    return raw


AVAILABLE_MODELS = registry.MODELS


def extract_json(raw: str) -> dict:
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
    raw = clean_json_response(raw)
    try:
        return json.loads(raw)
    except Exception:
        a, b = raw.find("{"), raw.rfind("}")
        if a < 0 or b <= a:
            raise
        return json.loads(raw[a:b + 1])


class LLMCompiler:
    def __init__(self):
        self.active_model = config.MODEL_PRIMARY
        self.last_run: dict = {}

    def set_model(self, model_id: str) -> str:
        if model_id in registry.BY_ID:
            self.active_model = model_id
        return self.active_model

    def _info(self, model_id: str, **extra) -> dict:
        info = registry.get(model_id)
        d = {"model": model_id, "model_name": info["name"], "provider": info["provider_label"]}
        d.update(extra)
        return d

    def compile(self, user_text: str, state: State, preferred_model: str = None) -> Tuple[m.Plan, str]:
        scan_user_text(user_text)

        fast = fast_path(user_text, state)
        if fast is not None:
            self.last_run = {"model": "fast_path", "model_name": "Fast Path", "provider": "Local", "llm_ms": 0}
            return fast, "fast_path"

        target = preferred_model or self.active_model
        t0 = time.perf_counter()

        if target == "mock" or config.LLM_MOCK:
            plan = compile_mock(user_text, state)
            self.last_run = self._info("mock", llm_ms=int((time.perf_counter() - t0) * 1000))
            return plan, "mock"

        state_desc = build_state_descriptor(state)
        chain = [target] + registry.fallback_chain(exclude=target)
        chain = [x for x in chain if registry.has_key(registry.get(x)["provider"])]

        if target in chain:
            cached = cache.get(user_text, state_desc, target)
            if cached:
                try:
                    plan = m.Plan.model_validate(cached)
                    self.last_run = self._info(target, llm_ms=int((time.perf_counter() - t0) * 1000), cached=True)
                    return plan, f"cache:{target}"
                except Exception:
                    pass

        user_prompt = (
            f"ТЕКУЩЕЕ СОСТОЯНИЕ (State Metadata):\n{json.dumps(state_desc, ensure_ascii=False, indent=2)}\n\n"
            f"ЗАПРОС ПОЛЬЗОВАТЕЛЯ:\n«{user_text}»\n\n"
            f"Сформируй валидный JSON согласно инструкции."
        )

        last_error = None
        for model in chain:
            if not limiter.can_call(model):
                logger.warning("Rate limit hit for model %s, trying fallback", model)
                continue
            try:
                plan = self._call(model, user_prompt)
                limiter.record_call(model)
                cache.set(user_text, state_desc, model, plan.model_dump())
                self.last_run = self._info(model, llm_ms=int((time.perf_counter() - t0) * 1000),
                                           fallback_from=target if model != target else None)
                return plan, model
            except Exception as e:
                logger.warning("Error with model %s: %s", model, e)
                last_error = e

        reason = str(last_error)[:160] if last_error else "нет ключей API для выбранных моделей"
        logger.error("All models failed or unavailable (%s). Falling back to local engine.", reason)
        plan = compile_mock(user_text, state)
        self.last_run = self._info("mock", llm_ms=int((time.perf_counter() - t0) * 1000), fallback_from=target,
                                   fallback_reason=reason)
        return plan, "mock_fallback"

    def _call(self, model: str, user_prompt: str) -> m.Plan:
        provider = registry.get(model)["provider"]
        if provider == "openrouter":
            return self._call_openrouter(model, user_prompt)
        return self._call_gemini(model, user_prompt)

    def _call_openrouter(self, model: str, user_prompt: str) -> m.Plan:
        client = OpenAI(base_url=config.OPENROUTER_BASE_URL, api_key=config.OPENROUTER_API_KEY, timeout=60.0,
                        default_headers={"HTTP-Referer": "https://bibot.local", "X-Title": "BiBot"})
        kwargs = {}
        if not registry.get(model)["reasoning"]:
            kwargs["response_format"] = {"type": "json_object"}
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_prompt}],
            temperature=0.1,
            **kwargs,
        )
        text = resp.choices[0].message.content or ""
        return m.Plan.model_validate(extract_json(text))

    def _call_gemini(self, model: str, user_prompt: str) -> m.Plan:
        url = GEMINI_API_URL.format(model=model)
        params = {"key": config.GEMINI_API_KEY}
        payload = {
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "generation_config": {"response_mime_type": "application/json", "temperature": 0.1},
        }
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, params=params, json=payload)
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            candidates = resp.json().get("candidates", [])
            if not candidates:
                raise RuntimeError("Empty candidates from Gemini")
            text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
            return m.Plan.model_validate(extract_json(text))


llm_compiler = LLMCompiler()
