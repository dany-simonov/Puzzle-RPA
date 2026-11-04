from dataclasses import dataclass, field, replace
import copy
import uuid

import polars as pl

from backend.engine.workspace import CalcColumn, Workspace


@dataclass(frozen=True)
class State:
    ws: Workspace | None = None
    query: str = ""
    title: str = ""
    fetch: dict = field(default_factory=dict)
    charts: tuple = ()
    controls: dict = field(default_factory=dict)
    kpis: tuple = ()
    summary_template: str | None = None
    preset: str | None = None
    dashboard_id: str | None = None
    label: str = ""

    @property
    def has_data(self) -> bool:
        return self.ws is not None

    @property
    def has_dashboard(self) -> bool:
        return bool(self.charts)

    def edit(self, **kw) -> "State":
        return replace(self, **kw)


def state_to_json(s: State) -> dict:
    ws = s.ws
    return {
        "query": s.query,
        "title": s.title,
        "fetch": s.fetch,
        "dims": list(ws.dims) if ws else [],
        "measures": list(ws.measures) if ws else [],
        "step_months": ws.step_months if ws else 1,
        "calc": [c.to_dict() for c in ws.calc] if ws else [],
        "charts": list(s.charts),
        "controls": s.controls,
        "kpis": list(s.kpis),
        "summary_template": s.summary_template,
        "preset": s.preset,
        "row_count": ws.base.height if ws else 0,
    }


def state_from_json(d: dict, df: pl.DataFrame | None, dashboard_id: str | None = None) -> State:
    ws = None
    if df is not None:
        ws = Workspace(df, tuple(d["dims"]), tuple(d["measures"]), tuple(CalcColumn.from_dict(c) for c in d["calc"]), d.get("step_months", 1))
    return State(
        ws=ws,
        query=d.get("query", ""),
        title=d.get("title", ""),
        fetch=d.get("fetch", {}),
        charts=tuple(d.get("charts", [])),
        controls=copy.deepcopy(d.get("controls", {})),
        kpis=tuple(d.get("kpis", [])),
        summary_template=d.get("summary_template"),
        preset=d.get("preset"),
        dashboard_id=dashboard_id,
        label="Открыт сохранённый дашборд",
    )


class Session:
    def __init__(self, sid: str | None = None):
        self.id = sid or uuid.uuid4().hex[:12]
        self.states: list[State] = [State()]
        self.ptr = 0
        self.history_text: list[dict] = []

    @property
    def state(self) -> State:
        return self.states[self.ptr]

    def commit(self, new: State, label: str) -> State:
        new = new.edit(label=label)
        self.states = self.states[: self.ptr + 1] + [new]
        if len(self.states) > 10:
            self.states = self.states[-10:]
            self.ptr = len(self.states) - 1
        else:
            self.ptr += 1
        return new

    def can_undo(self) -> bool:
        return self.ptr > 0

    def can_redo(self) -> bool:
        return self.ptr < len(self.states) - 1

    def undo(self, steps: int = 1) -> list[str]:
        undone = []
        for _ in range(max(steps, 1)):
            if not self.can_undo():
                break
            undone.append(self.state.label)
            self.ptr -= 1
        return undone

    def redo(self) -> str | None:
        if not self.can_redo():
            return None
        self.ptr += 1
        return self.state.label

    def history(self) -> list[dict]:
        return [{"idx": i, "label": s.label, "current": i == self.ptr} for i, s in enumerate(self.states) if i > 0]
