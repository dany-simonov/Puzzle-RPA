from dataclasses import dataclass, field, replace
import re

import polars as pl

from backend.engine import builtins, formulas
from backend.engine.registry import DIMS, MEASURES


@dataclass(frozen=True)
class CalcColumn:
    name: str
    label: str
    formula: dict
    fmt: str
    depends_on: tuple
    window: bool

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "label": self.label,
            "formula": self.formula,
            "fmt": self.fmt,
            "depends_on": list(self.depends_on),
            "window": self.window,
        }

    @staticmethod
    def from_dict(d: dict) -> "CalcColumn":
        return CalcColumn(d["name"], d["label"], d["formula"], d["fmt"], tuple(d["depends_on"]), d["window"])


_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "y",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def slug(text: str) -> str:
    s = "".join(_TRANSLIT.get(ch, ch) for ch in text.lower())
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    if not s or not s[0].isalpha():
        s = "calc_" + s
    return s[:39]


@dataclass(frozen=True)
class Workspace:
    base: pl.DataFrame
    dims: tuple
    measures: tuple
    calc: tuple = ()
    step_months: int = 1

    @property
    def base_columns(self) -> list[str]:
        return [*self.dims, *self.measures]

    def calc_map(self) -> dict[str, CalcColumn]:
        return {c.name: c for c in self.calc}

    def known(self) -> set[str]:
        return {*self.measures, *(c.name for c in self.calc), *builtins.available(self.measures)}

    def label(self, name: str) -> str:
        if name in DIMS:
            return DIMS[name].label
        if name in MEASURES:
            return MEASURES[name].label
        if name in builtins.BUILTINS:
            return builtins.BUILTINS[name]["label"]
        c = self.calc_map().get(name)
        return c.label if c else name

    def frame(self) -> pl.DataFrame:
        df = self.base
        cm = self.calc_map()
        order = formulas.topo_order({c.name: set(c.depends_on) for c in self.calc})
        for name in order:
            c = cm[name]
            df = formulas.compute_column(df, list(self.dims), name, c.formula, self.step_months)
        return df

    def _make(self, name: str, label: str, formula: dict, fmt: str | None, exclude: str | None = None) -> CalcColumn:
        node = formulas.normalize(formula)
        known = {*self.measures, *(c.name for c in self.calc if c.name != exclude)}
        used = formulas.validate(node, known, list(self.dims))
        return CalcColumn(
            name=name,
            label=label,
            formula=node,
            fmt=fmt or formulas.infer_format(node),
            depends_on=tuple(sorted(used)),
            window=formulas.has_window(node),
        )

    def add_calc(self, name: str, label: str, formula: dict, fmt: str | None = None) -> "Workspace":
        name = name if formulas.NAME_RE.match(name or "") else slug(label or name or "calc")
        if name in self.base_columns or name in self.calc_map():
            base, i = name, 2
            while name in self.base_columns or name in self.calc_map():
                name = f"{base[:36]}_{i}"
                i += 1
        col = self._make(name, label or name, formula, fmt)
        ws = replace(self, calc=(*self.calc, col))
        ws.frame()
        return ws

    def mutate_calc(self, name: str, formula: dict, label: str | None = None, fmt: str | None = None) -> "Workspace":
        cm = self.calc_map()
        if name not in cm:
            raise formulas.FormulaError(f"Расчётная колонка «{name}» не найдена")
        old = cm[name]
        new = self._make(name, label or old.label, formula, fmt, exclude=name)
        cols = tuple(new if c.name == name else c for c in self.calc)
        formulas.topo_order({c.name: set(c.depends_on) for c in cols})
        ws = replace(self, calc=cols)
        ws.frame()
        return ws

    def remove_calc(self, name: str) -> "Workspace":
        dependents = [c.label for c in self.calc if name in c.depends_on]
        if dependents:
            raise formulas.FormulaError(f"От колонки зависят: {', '.join(dependents)}. Сначала удалите их.")
        return replace(self, calc=tuple(c for c in self.calc if c.name != name))

    def dependents_of(self, name: str) -> list[str]:
        out, stack = [], [name]
        while stack:
            cur = stack.pop()
            for c in self.calc:
                if cur in c.depends_on and c.name not in out:
                    out.append(c.name)
                    stack.append(c.name)
        return out

    def schema(self) -> list[dict]:
        cols = [{"name": d, "label": DIMS[d].label, "role": "dimension" if d != "period" else "time"} for d in self.dims]
        cols += [{"name": m, "label": MEASURES[m].label, "role": "measure", "unit": MEASURES[m].unit} for m in self.measures]
        cols += [{"name": c.name, "label": c.label, "role": "calc", "fmt": c.fmt, "window": c.window} for c in self.calc]
        return cols
