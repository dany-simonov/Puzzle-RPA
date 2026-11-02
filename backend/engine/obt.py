from dataclasses import dataclass, field
from datetime import date
import time

import polars as pl

from backend.data.source import DataSource
from backend.engine.registry import DIMS, MEASURES, STREAMS, STREAM_DIM_ATTR
from backend.guardrails.ast_validator import validate_sql
from backend.guardrails.audit import GuardrailError
from backend.guardrails.keyword_scanner import scan_sql

NULL_LABEL = "Не определено"


@dataclass
class FetchSpec:
    dims: list[str]
    measures: list[str]
    date_from: date | None = None
    date_to: date | None = None
    filters: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class FetchResult:
    df: pl.DataFrame
    sql: str
    ms: float
    dropped_measures: list[str]
    spec: FetchSpec


def _next_month(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def _stream_sql(stream: str, spec: FetchSpec, params: list) -> str | None:
    attr = STREAM_DIM_ATTR[stream]
    for dim in spec.filters:
        if getattr(DIMS[dim], attr) is None:
            return None

    select, group = [], []
    for dim in spec.dims:
        expr = getattr(DIMS[dim], attr)
        if expr is None:
            select.append(f"CAST(NULL AS VARCHAR) AS {dim}" if DIMS[dim].kind != "time" else f"CAST(NULL AS DATE) AS {dim}")
        else:
            select.append(f"{expr} AS {dim}")
            group.append(expr)
    for key in spec.measures:
        m = MEASURES[key]
        select.append(f"{m.expr} AS {key}" if m.stream == stream else f"CAST(0 AS DOUBLE) AS {key}")

    where = []
    if spec.date_from is not None:
        if stream == "plan":
            where.append("sp.plan_month >= ?")
        else:
            where.append("date_trunc('month', s.sale_date) >= ?")
        params.append(spec.date_from)
    if spec.date_to is not None:
        if stream == "plan":
            where.append("sp.plan_month <= ?")
            params.append(spec.date_to)
        else:
            where.append("s.sale_date < ?")
            params.append(_next_month(spec.date_to))
    for dim, values in spec.filters.items():
        marks = ", ".join("?" for _ in values)
        where.append(f"{getattr(DIMS[dim], attr)} IN ({marks})")
        params.extend(values)

    sql = f"SELECT {', '.join(select)} FROM {STREAMS[stream]}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    if group:
        sql += " GROUP BY " + ", ".join(group)
    return sql


def build_sql(spec: FetchSpec) -> tuple[str, list, list[str]]:
    for d in spec.dims:
        if d not in DIMS:
            raise ValueError(f"Неизвестный разрез: {d}")
    for m in spec.measures:
        if m not in MEASURES:
            raise ValueError(f"Неизвестная метрика: {m}")
    for d in spec.filters:
        if d not in DIMS or d == "period":
            raise ValueError(f"Фильтр по разрезу «{d}» не поддерживается")
    if not spec.measures:
        raise ValueError("Не выбрано ни одной метрики")

    params: list = []
    parts = []
    used_streams = []
    for stream in ("plan", "fact", "disc"):
        if not any(MEASURES[m].stream == stream for m in spec.measures):
            continue
        sql = _stream_sql(stream, spec, params)
        if sql is not None:
            parts.append(sql)
            used_streams.append(stream)
    if not parts:
        raise ValueError("Для выбранных фильтров нет подходящих источников данных")

    dropped = [m for m in spec.measures if MEASURES[m].stream not in used_streams]

    dims = ", ".join(spec.dims)
    measure_sel = ", ".join(f"CAST(SUM({m}) AS DOUBLE) AS {m}" for m in spec.measures)
    outer_select = (dims + ", " if dims else "") + measure_sel
    sql = f"SELECT {outer_select} FROM ({' UNION ALL '.join(parts)}) AS u"
    if spec.dims:
        sql += f" GROUP BY {dims} ORDER BY {dims}"
    return sql, params, dropped


def fetch(source: DataSource, spec: FetchSpec) -> FetchResult:
    sql, params, dropped = build_sql(spec)
    scan_sql(sql)
    safe_sql = validate_sql(sql, dialect=source.dialect)
    started = time.perf_counter()
    df = source.query(safe_sql, params)
    ms = (time.perf_counter() - started) * 1000
    for dim in spec.dims:
        if dim != "period":
            df = df.with_columns(pl.col(dim).fill_null(NULL_LABEL))
    return FetchResult(df=df, sql=safe_sql, ms=ms, dropped_measures=dropped, spec=spec)
