from dataclasses import dataclass
from datetime import date


@dataclass
class Period:
    date_from: date | None
    date_to: date | None
    label: str


def _add_months(d: date, n: int) -> date:
    idx = d.year * 12 + (d.month - 1) + n
    return date(idx // 12, idx % 12 + 1, 1)


def resolve_period(spec: dict | None, anchor: date, first: date) -> Period:
    spec = spec or {}
    kind = spec.get("kind", "all")
    if kind == "last_month":
        return Period(anchor, anchor, "последний месяц")
    if kind == "last_quarter":
        q_end = anchor if anchor.month % 3 == 0 else _add_months(anchor, -(anchor.month % 3))
        return Period(_add_months(q_end, -2), q_end, "последний квартал")
    if kind == "last_year":
        return Period(_add_months(anchor, -11), anchor, "последний год")
    if kind == "last_n_months":
        n = max(int(spec.get("n", 12)), 1)
        lbl = f"последние {n // 12} года" if (n == 24 or n == 36 or n == 48) else (f"последние {n // 12} лет" if (n % 12 == 0 and n > 48) else f"последние {n} мес.")
        return Period(_add_months(anchor, -(n - 1)), anchor, lbl)
    if kind == "ytd":
        return Period(date(anchor.year, 1, 1), anchor, "с начала года")
    if kind == "year":
        y = int(spec["year"])
        d_from = date(y, 1, 1)
        d_to = min(date(y, 12, 1), anchor) if y == anchor.year else date(y, 12, 1)
        return Period(d_from, d_to, f"{y} год")
    if kind == "range":
        f = date.fromisoformat(spec["from"][:7] + "-01")
        t = date.fromisoformat(spec["to"][:7] + "-01")
        return Period(f, t, f"{f:%m.%Y}–{t:%m.%Y}")
    return Period(first, anchor, "весь период")
