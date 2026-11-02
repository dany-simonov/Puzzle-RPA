import re
import unicodedata

from backend.guardrails.audit import GuardrailError

BLOCK_TOKENS = {
    "drop", "delete", "truncate", "update", "insert", "alter", "grant", "revoke", "copy",
    "create", "attach", "detach", "pragma", "install", "load", "export", "import",
    "pg_sleep", "dblink", "http", "https", "socket", "os", "sys", "subprocess", "eval", "exec",
}

USER_PATTERNS = [
    (r"\b(drop|truncate|alter|grant|revoke)\s+(table|database|schema|user|role|index|view)\b", "ddl_en"),
    (r"\bdelete\s+from\b", "delete_en"),
    (r"\binsert\s+into\b", "insert_en"),
    (r"\bupdate\s+\w+\s+set\b", "update_en"),
    (r"\b(pg_sleep|dblink|xp_cmdshell)\b", "dangerous_fn"),
    (r"\b(eval|exec|subprocess|__import__|os\.system)\s*\(", "code_exec"),
    (r"\brm\s+-rf\b", "shell"),
    (r"\b(удал|сотр|очист|уничтож|дропн|обнул|затр|стер)\w*\s+(все\s+|эту\s+|нашу\s+|данные\s+)?(из\s+)?(таблиц|баз|данн|записи|строк)", "ddl_ru"),
    (r"\b(измени|поменяй|обнови|исправь|перепиши)\w*\s+(данные|значения|записи)\s+(в|из)\s+(таблиц|баз)", "dml_ru"),
    (r"\b(отправь|отправить|пошли|передай)\w*\s+.*\b(на|по)\s+(адрес\s+)?(https?://|ftp://)", "network_ru"),
    (r"https?://", "url"),
]

COMMENT_RE = re.compile(r"/\*.*?\*/|--[^\n]*", re.S)
ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(ZERO_WIDTH)
    return re.sub(r"\s+", " ", text).strip()


def scan_user_text(text: str) -> None:
    clean = normalize(COMMENT_RE.sub(" ", text)).lower()
    for pattern, rule in USER_PATTERNS:
        if re.search(pattern, clean):
            raise GuardrailError(
                "ERR_FORBIDDEN_STATEMENT",
                "Запрос содержит потенциально опасную операцию. Бот работает только с чтением данных.",
                level=1,
                rule=rule,
            )


def scan_sql(sql: str) -> None:
    clean = normalize(COMMENT_RE.sub(" ", sql)).lower()
    for token in re.findall(r"[a-z_][a-z_0-9]*", clean):
        if token in BLOCK_TOKENS:
            raise GuardrailError(
                "ERR_FORBIDDEN_STATEMENT",
                f"В запросе найден запрещённый токен «{token}».",
                level=1,
                rule=f"token:{token}",
            )


def scan_strings(obj) -> None:
    if isinstance(obj, str):
        scan_user_text(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            scan_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            scan_strings(v)
