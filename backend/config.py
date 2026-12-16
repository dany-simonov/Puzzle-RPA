from pathlib import Path
import os

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _path(name: str, default: str) -> Path:
    p = Path(os.getenv(name, default))
    return p if p.is_absolute() else ROOT / p


DATA_DIR = _path("DATA_DIR", "data")
STORAGE_DIR = _path("STORAGE_DIR", "storage")
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL_PRIMARY = os.getenv("MODEL_PRIMARY", "deepseek/deepseek-chat")
MODEL_FALLBACK = os.getenv("MODEL_FALLBACK", "gemini-3.5-flash")
MODEL_LAST_RESORT = os.getenv("MODEL_LAST_RESORT", "gemini-3.5-flash-lite")
HEALTH_CACHE_SEC = 45
LLM_CACHE_ENABLED = os.getenv("LLM_CACHE_ENABLED", "true").lower() == "true"
LLM_MOCK = os.getenv("LLM_MOCK", "false").lower() == "true"

MAX_ROWS = 500_000
DB_TIMEOUT_SEC = 5.0
CALC_TIMEOUT_SEC = 1.0
