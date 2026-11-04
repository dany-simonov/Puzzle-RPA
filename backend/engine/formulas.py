import math
import re
from dataclasses import dataclass, field

import polars as pl

MAX_DEPTH = 12
MAX_NODES = 80
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
STATS = {"mean", "median", "min", "max", "sum"}
UNITS = {"period", "year"}


class FormulaError(ValueError):
    pass


def normalize(node):
    if not isinstance(node, dict) or "op" not in node:
        raise FormulaError("Узел формулы должен быть объектом с полем op")
    op = node["op"]
    if op == "lit":
        return {"op": "const", "value": node.get("value")}
    if op == "pct_change":
        arg = normalize(node["arg"])
        lag = {"op": "lag", "arg": arg, "n": node.get("n", 1), "unit": node.get("unit", "period")}
        return {
            "op": "mul",
            "args": [{"op": "div", "args": [{"op": "sub", "args": [arg, lag]}, lag]}, {"op": "const", "value": 100}],
        }
    if op == "diff":
        arg = normalize(node["arg"])
        lag = {"op": "lag", "arg": arg, "n": node.get("n", 1), "unit": node.get("unit", "period")}
        return {"op": "sub", "args": [arg, lag]}
    out = dict(node)
    if "args" in out:
        out["args"] = [normalize(a) for a in out["args"]]
    if "arg" in out:
        out["arg"] = normalize(out["arg"])
    return out


def validate(node, known_cols: set[str], dims: list[str] | None = None, _depth=0, _count=None) -> set[str]:
    if _count is None:
        _count = [0]
    _count[0] += 1
    if _count[0] > MAX_NODES:
        raise FormulaError("Формула слишком большая")
    if _depth > MAX_DEPTH:
        raise FormulaError("Формула слишком глубокая")
    if not isinstance(node, dict):
        raise FormulaError("Некорректный узел формулы")
    op = node.get("op")
    used: set[str] = set()
    if op == "col":
        name = node.get("name")
        if name not in known_cols:
            raise FormulaError(f"Неизвестная колонка «{name}»")
        used.add(name)
    elif op == "const":
        v = node.get("value")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise FormulaError("Константа должна быть конечным числом")
    elif op in ("add", "sub", "mul", "div"):
        args = node.get("args")
        if not isinstance(args, list) or len(args) < 2 or (op in ("sub", "div") and len(args) != 2):
            raise FormulaError(f"Операция {op} требует аргументы")
        for a in args:
            used |= validate(a, known_cols, dims, _depth + 1, _count)
    elif op in ("neg", "abs", "lag", "cumsum", "share", "rank", "group_stat"):
        if "arg" not in node:
            raise FormulaError(f"Операция {op} требует arg")
        used |= validate(node["arg"], known_cols, dims, _depth + 1, _count)
        if op == "lag":
            n = node.get("n", 1)
            if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 36:
                raise FormulaError("lag.n должен быть целым от 1 до 36")
            if node.get("unit", "period") not in UNITS:
                raise FormulaError("lag.unit: period или year")
        if op == "group_stat" and node.get("stat") not in STATS:
            raise FormulaError(f"group_stat.stat должен быть из {sorted(STATS)}")
        if op in ("share", "rank", "group_stat"):
            within = node.get("within", [])
            if not isinstance(within, list) or any(not isinstance(w, str) for w in within):
                raise FormulaError("within должен быть списком разрезов")
            if dims is not None:
                for w in within:
                    if w not in dims:
                        raise FormulaError(f"Разрез «{w}» отсутствует в таблице")
        if op in ("lag", "cumsum") and dims is not None and "period" not in dims:
            raise FormulaError("Для динамики и накопительного итога в таблице нужен разрез «Период»")
    else:
        raise FormulaError(f"Неизвестная операция «{op}»")
    return used


def infer_format(node) -> str:
    if node.get("op") == "mul":
        for a in node["args"]:
            if a.get("op") == "const" and a.get("value") == 100:
                return "percent"
    if node.get("op") in ("share",):
        return "percent"
    return "number"


def has_window(node) -> bool:
    if node.get("op") in ("lag", "cumsum", "share", "rank", "group_stat"):
        return True
    for a in node.get("args", []):
        if has_window(a):
            return True
    return has_window(node["arg"]) if "arg" in node else False


class Compiler:
    def __init__(self, df: pl.DataFrame, dims: list[str], step_months: int = 1):
        self.df = df.with_row_index("__rid")
        self.dims = dims
        self.step = step_months
        self.n = 0

    def _tmp(self) -> str:
        self.n += 1
        return f"__t{self.n}"

    def _materialize(self, expr: pl.Expr) -> str:
        name = self._tmp()
        self.df = self.df.with_columns(expr.alias(name))
        return name

    def expr(self, node) -> pl.Expr:
        op = node["op"]
        if op == "col":
            return pl.col(node["name"])
        if op == "const":
            return pl.lit(float(node["value"]))
        if op == "add":
            e = self.expr(node["args"][0])
            for a in node["args"][1:]:
                e = e + self.expr(a)
            return e
        if op == "mul":
            e = self.expr(node["args"][0])
            for a in node["args"][1:]:
                e = e * self.expr(a)
            return e
        if op == "sub":
            return self.expr(node["args"][0]) - self.expr(node["args"][1])
        if op == "div":
            num, den = self.expr(node["args"][0]), self.expr(node["args"][1])
            return pl.when(den.is_not_null() & (den != 0)).then(num / den).otherwise(None)
        if op == "neg":
            return -self.expr(node["arg"])
        if op == "abs":
            return self.expr(node["arg"]).abs()
        keys = [d for d in self.dims if d != "period"]
        if op == "lag":
            v = self._materialize(self.expr(node["arg"]))
            months = node.get("n", 1) * (12 if node.get("unit") == "year" else self.step)
            lag_name = self._tmp()
            shifted = self.df.select(
                [*keys, (pl.col("period").dt.offset_by(f"{months}mo")).alias("period"), pl.col(v).alias(lag_name)]
            ).unique(subset=[*keys, "period"], keep="first")
            self.df = self.df.join(shifted, on=[*keys, "period"], how="left", maintain_order="left")
            return pl.col(lag_name)
        if op == "cumsum":
            v = self._materialize(self.expr(node["arg"]))
            self.df = self.df.sort([*keys, "period"], maintain_order=True)
            name = self._tmp()
            self.df = self.df.with_columns(
                (pl.col(v).fill_null(0).cum_sum().over(keys) if keys else pl.col(v).fill_null(0).cum_sum()).alias(name)
            )
            return pl.col(name)
        v = self._materialize(self.expr(node["arg"]))
        within = node.get("within", [])
        if op == "share":
            total = pl.col(v).sum().over(within) if within else pl.col(v).sum()
            return pl.when(total.is_not_null() & (total != 0)).then(pl.col(v) / total * 100.0).otherwise(None)
        if op == "rank":
            r = pl.col(v).rank(method="dense", descending=bool(node.get("desc", True)))
            return (r.over(within) if within else r).cast(pl.Float64)
        if op == "group_stat":
            col = pl.col(v)
            stat = {"mean": col.mean(), "median": col.median(), "min": col.min(), "max": col.max(), "sum": col.sum()}[node["stat"]]
            return stat.over(within) if within else stat
        raise FormulaError(f"Неизвестная операция «{op}»")

    def evaluate(self, node, name: str) -> pl.DataFrame:
        e = self.expr(node)
        out = self.df.with_columns(e.alias(name)).sort("__rid")
        return out


def compute_column(df: pl.DataFrame, dims: list[str], name: str, node: dict, step_months: int = 1) -> pl.DataFrame:
    comp = Compiler(df, dims, step_months)
    full = comp.evaluate(node, name)
    return df.with_columns(full[name])


def topo_order(columns: dict[str, set[str]]) -> list[str]:
    order, done, active = [], set(), set()

    def visit(n):
        if n in done:
            return
        if n in active:
            raise FormulaError(f"Циклическая зависимость вокруг «{n}»")
        active.add(n)
        for d in columns.get(n, ()):
            if d in columns:
                visit(d)
        active.discard(n)
        done.add(n)
        order.append(n)

    for n in columns:
        visit(n)
    return order
