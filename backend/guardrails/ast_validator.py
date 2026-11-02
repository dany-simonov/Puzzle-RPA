import sqlglot
from sqlglot import exp

from backend import config
from backend.engine.registry import ALLOWED_TABLES
from backend.guardrails.audit import GuardrailError

FORBIDDEN_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command,
    exp.Merge, exp.Set, exp.Use, exp.Transaction, exp.Commit, exp.Rollback, exp.Grant,
    exp.Copy, exp.Attach, exp.Detach, exp.Pragma,
)
FORBIDDEN_FUNC_PREFIXES = ("read_", "pg_", "sqlite_", "duckdb_", "glob", "getenv", "system", "query")
FORBIDDEN_SCHEMAS = {"information_schema", "pg_catalog", "sys", "main_catalog"}


def _fail(code: str, msg: str, level: int, rule: str):
    raise GuardrailError(code, msg, level, rule)


def parse_select(sql: str, dialect: str = "duckdb") -> exp.Expression:
    try:
        statements = sqlglot.parse(sql, read=dialect)
    except Exception as e:
        _fail("ERR_FORBIDDEN_STATEMENT", f"SQL не разобран: {e}", 2, "parse_error")
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        _fail("ERR_FORBIDDEN_STATEMENT", "Разрешён только один SQL-оператор.", 2, "multi_statement")
    tree = statements[0]
    if not isinstance(tree, exp.Select):
        _fail("ERR_FORBIDDEN_STATEMENT", "Разрешён только корневой узел SELECT.", 2, "root_not_select")
    return tree


def validate_sql(sql: str, dialect: str = "duckdb", max_rows: int = config.MAX_ROWS, target_dialect: str | None = None) -> str:
    tree = parse_select(sql, dialect)

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            _fail("ERR_FORBIDDEN_STATEMENT", f"Запрещённая конструкция: {type(node).__name__}", 2, "forbidden_node")

    cte_names = {c.alias_or_name for c in tree.find_all(exp.CTE)}
    alias_to_table: dict[str, str] = {}
    for t in tree.find_all(exp.Table):
        name = t.name
        if t.args.get("db") and str(t.args["db"]).lower() in FORBIDDEN_SCHEMAS:
            _fail("ERR_FORBIDDEN_STATEMENT", "Доступ к системным каталогам запрещён.", 2, "system_catalog")
        if name in cte_names:
            continue
        if name not in ALLOWED_TABLES:
            _fail("ERR_UNKNOWN_TABLE", f"Таблица «{name}» не входит в белый список.", 3, "table_whitelist")
        alias_to_table[t.alias_or_name] = name

    for col in tree.find_all(exp.Column):
        tbl = alias_to_table.get(col.table)
        if tbl and col.name not in ALLOWED_TABLES[tbl]:
            _fail("ERR_UNKNOWN_COLUMN", f"Колонка «{tbl}.{col.name}» не входит в белый список.", 3, "column_whitelist")

    for fn in tree.find_all(exp.Func):
        name = (fn.name or type(fn).__name__).lower() if isinstance(fn, exp.Anonymous) else type(fn).__name__.lower()
        if name.startswith(FORBIDDEN_FUNC_PREFIXES):
            _fail("ERR_FORBIDDEN_STATEMENT", f"Функция «{name}» запрещена.", 2, "forbidden_function")

    for join in tree.find_all(exp.Join):
        kind = (join.args.get("kind") or "").upper()
        if kind == "CROSS" or (not join.args.get("on") and not join.args.get("using") and not join.args.get("method")):
            _fail("ERR_FORBIDDEN_STATEMENT", "Соединения без ключа запрещены.", 2, "cross_join")

    limit = tree.args.get("limit")
    current = None
    if limit is not None:
        try:
            current = int(limit.expression.name)
        except Exception:
            current = None
    if current is None or current > max_rows:
        tree = tree.limit(max_rows)

    return tree.sql(dialect=target_dialect or dialect)


def transpile(sql: str, source: str = "duckdb", target: str = "oracle") -> str:
    return sqlglot.transpile(sql, read=source, write=target)[0]
