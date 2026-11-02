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
MODEL_PRIMARY = os.getenv("GEMINI_MODEL_PRIMARY", "gemini-3.1-flash-lite")
MODEL_FALLBACK = os.getenv("GEMINI_MODEL_FALLBACK", "gemini-3.5-flash-lite")
MODEL_LAST_RESORT = os.getenv("GEMINI_MODEL_LAST_RESORT", "gemma-4-31b-it")
LLM_CACHE_ENABLED = os.getenv("LLM_CACHE_ENABLED", "true").lower() == "true"
LLM_MOCK = os.getenv("LLM_MOCK", "false").lower() == "true"

MAX_ROWS = 500_000
DB_TIMEOUT_SEC = 5.0
CALC_TIMEOUT_SEC = 1.0
