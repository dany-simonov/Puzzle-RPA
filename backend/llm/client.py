import json
import logging
import re
from typing import Tuple

import httpx

from backend import config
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


class LLMCompiler:
    def __init__(self):
        self.models_chain = [
            config.MODEL_PRIMARY,
            config.MODEL_FALLBACK,
            config.MODEL_LAST_RESORT,
        ]

    def compile(self, user_text: str, state: State) -> Tuple[m.Plan, str]:
        """
        Translates user text to a Plan of DSL commands.
        Returns (Plan, source_info: "fast_path"|"cache"|model_name|"mock").
        """
        # Guardrail level 1 scan
        scan_user_text(user_text)

        # 1. Deterministic fast path
        fast = fast_path(user_text, state)
        if fast is not None:
            return fast, "fast_path"

        # 2. Check if mock mode is forced or API key missing
        if config.LLM_MOCK or not config.GEMINI_API_KEY:
            mock_plan = compile_mock(user_text, state)
            return mock_plan, "mock"

        state_desc = build_state_descriptor(state)

        # 3. Disk Cache check
        for model in self.models_chain:
            cached = cache.get(user_text, state_desc, model)
            if cached:
                try:
                    return m.Plan.model_validate(cached), f"cache:{model}"
                except Exception:
                    pass

        # 4. Fallback chain through available models
        user_prompt = (
            f"ТЕКУЩЕЕ СОСТОЯНИЕ (State Metadata):\n{json.dumps(state_desc, ensure_ascii=False, indent=2)}\n\n"
            f"ЗАПРОС ПОЛЬЗОВАТЕЛЯ:\n«{user_text}»\n\n"
            f"Сформируй валидный JSON согласно инструкции."
        )

        last_error = None
        for model in self.models_chain:
            if not limiter.can_call(model):
                logger.warning("Rate limit hit for model %s, trying fallback", model)
                continue

            try:
                plan = self._call_gemini(model, user_prompt)
                limiter.record_call(model)
                cache.set(user_text, state_desc, model, plan.model_dump())
                return plan, model
            except Exception as e:
                logger.warning("Error with model %s: %s", model, e)
                last_error = e

        logger.error("All models in chain failed or exhausted limits. Falling back to mock. Last err: %s", last_error)
        mock_plan = compile_mock(user_text, state)
        return mock_plan, "mock_fallback"

    def _call_gemini(self, model: str, user_prompt: str) -> m.Plan:
        url = GEMINI_API_URL.format(model=model)
        headers = {"Content-Type": "application/json"}
        params = {"key": config.GEMINI_API_KEY}

        payload = {
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "generation_config": {
                "response_mime_type": "application/json",
                "temperature": 0.1,
            },
        }

        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, headers=headers, params=params, json=payload)
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")

            data = resp.json()
            candidates = data.get("candidates", [])
            if not candidates:
                raise RuntimeError("Empty candidates from Gemini")

            text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
            clean = clean_json_response(text)
            parsed = json.loads(clean)
            return m.Plan.model_validate(parsed)


llm_compiler = LLMCompiler()
