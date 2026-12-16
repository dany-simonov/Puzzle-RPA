from backend import config

GROUP_CN = "Китайские модели (OpenRouter)"
GROUP_GOOGLE = "Модели Google"
GROUP_LOCAL = "Закрытый контур"

MODELS = [
    {"id": "deepseek/deepseek-chat", "name": "DeepSeek V3", "provider": "openrouter", "provider_label": "OpenRouter",
     "group": GROUP_CN, "desc": "Основная для SQL и аналитики", "reasoning": False},
    {"id": "deepseek/deepseek-r1-0528", "name": "DeepSeek R1", "provider": "openrouter", "provider_label": "OpenRouter",
     "group": GROUP_CN, "desc": "Глубокое планирование DAG и сложных метрик", "reasoning": True},
    {"id": "qwen/qwen-2.5-72b-instruct", "name": "Qwen 2.5 72B", "provider": "openrouter", "provider_label": "OpenRouter",
     "group": GROUP_CN, "desc": "Быстрая оркестрация и шаблоны", "reasoning": False},
    {"id": "z-ai/glm-4.6", "name": "GLM-4.6", "provider": "openrouter", "provider_label": "OpenRouter",
     "group": GROUP_CN, "desc": "Альтернативный китайский контур", "reasoning": False},
    {"id": "gemini-3.5-flash", "name": "Gemini 3.5 Flash", "provider": "gemini", "provider_label": "Google",
     "group": GROUP_GOOGLE, "desc": "Быстрая сбалансированная модель", "reasoning": False},
    {"id": "gemini-3.5-flash-lite", "name": "Gemini 3.5 Flash-Lite", "provider": "gemini", "provider_label": "Google",
     "group": GROUP_GOOGLE, "desc": "Сверхбыстрая экономичная модель", "reasoning": False},
    {"id": "mock", "name": "Локальный движок (Offline / vLLM)", "provider": "local", "provider_label": "Local",
     "group": GROUP_LOCAL, "desc": "Автономный режим без внешних API", "reasoning": False},
]

BY_ID = {x["id"]: x for x in MODELS}

DEFAULT_MODEL = "deepseek/deepseek-chat"


def get(model_id: str) -> dict:
    return BY_ID.get(model_id) or {"id": model_id, "name": model_id, "provider": "gemini", "provider_label": "Google",
                                   "group": GROUP_GOOGLE, "desc": "", "reasoning": False}


def has_key(provider: str) -> bool:
    if provider == "openrouter":
        return bool(config.OPENROUTER_API_KEY)
    if provider == "gemini":
        return bool(config.GEMINI_API_KEY)
    return True


def fallback_chain(exclude: str = "") -> list[str]:
    ids = [config.MODEL_PRIMARY, config.MODEL_FALLBACK, config.MODEL_LAST_RESORT]
    return [i for i in ids if i and i != exclude and i != "mock"]
