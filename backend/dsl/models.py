from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field


class Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


class PeriodSpec(Base):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    kind: Literal["all", "last_month", "last_quarter", "last_year", "last_n_months", "ytd", "year", "range"] = "all"
    n: Optional[int] = None
    year: Optional[int] = None
    from_: Optional[str] = Field(default=None, alias="from")
    to: Optional[str] = None

    def as_dict(self) -> dict:
        return {"kind": self.kind, "n": self.n, "year": self.year, "from": self.from_, "to": self.to}


class FetchBaseTable(Base):
    cmd: Literal["FETCH_BASE_TABLE"]
    dims: list[str] = Field(default_factory=lambda: ["period", "region", "outlet", "product"])
    measures: list[str] = Field(default_factory=lambda: ["plan_amount", "fact_amount"])
    period: Optional[PeriodSpec] = None
    filters: dict[str, list[str]] = Field(default_factory=dict)


class ShowTable(Base):
    cmd: Literal["SHOW_TABLE"]
    limit: int = 30


class AddCalcColumn(Base):
    cmd: Literal["ADD_CALC_COLUMN"]
    name: str
    label: str
    formula: dict
    fmt: Optional[Literal["number", "percent", "money", "int"]] = None


class MutateCalcColumn(Base):
    cmd: Literal["MUTATE_CALC_COLUMN"]
    name: str
    formula: dict
    label: Optional[str] = None
    fmt: Optional[Literal["number", "percent", "money", "int"]] = None


class RemoveCalcColumn(Base):
    cmd: Literal["REMOVE_CALC_COLUMN"]
    name: str


class Undo(Base):
    cmd: Literal["UNDO"]
    steps: int = 1


class Redo(Base):
    cmd: Literal["REDO"]


class BuildDashboard(Base):
    cmd: Literal["BUILD_DASHBOARD"]
    title: Optional[str] = None
    preset: Literal["auto", "plan_fact", "sales", "discounts"] = "auto"


class BindChartSpec(Base):
    cmd: Literal["BIND_CHART_SPEC"]
    slot: int = Field(ge=1, le=4)
    chart_type: Optional[Literal["grouped_bar", "bar", "donut", "hbar", "line", "area", "heatmap"]] = None
    title: Optional[str] = None
    x: Optional[str] = None
    series: Optional[str] = None
    metrics: Optional[list[str]] = None
    sort_by: Optional[str] = None
    sort_dir: Optional[Literal["asc", "desc"]] = None
    top_n: Optional[int] = Field(default=None, ge=1, le=50)
    last_period: Optional[bool] = None


class ConfigureControls(Base):
    cmd: Literal["CONFIGURE_CONTROLS"]
    filters: dict[str, list[str]] = Field(default_factory=dict)
    clear_filters: list[str] = Field(default_factory=list)
    slice: Optional[str] = None
    metric: Optional[str] = None
    granularity: Optional[Literal["month", "quarter", "year"]] = None
    view: Optional[Literal["abs", "pct", "dynamics"]] = None
    zoom_range: Optional[list[Any]] = None


class ClarifyIntent(Base):
    cmd: Literal["CLARIFY_INTENT"]
    question: str
    param: str = "period"
    options: list[str] = Field(default_factory=list)


class SaveDashboard(Base):
    cmd: Literal["SAVE_DASHBOARD"]
    name: Optional[str] = None
    as_new: bool = False


class OpenDashboard(Base):
    cmd: Literal["OPEN_DASHBOARD"]
    name: str


class ListDashboards(Base):
    cmd: Literal["LIST_DASHBOARDS"]
    query: Optional[str] = None
    sort: Literal["updated", "created", "name"] = "updated"


class RenameDashboard(Base):
    cmd: Literal["RENAME_DASHBOARD"]
    new_name: str
    name: Optional[str] = None


class DeleteDashboard(Base):
    cmd: Literal["DELETE_DASHBOARD"]
    name: Optional[str] = None


class CopyDashboard(Base):
    cmd: Literal["COPY_DASHBOARD"]
    new_name: Optional[str] = None


class RemoveKpiCard(Base):
    cmd: Literal["REMOVE_KPI_CARD"]
    id: Optional[str] = None
    label: Optional[str] = None


class RemoveChart(Base):
    cmd: Literal["REMOVE_CHART"]
    slot: int = Field(ge=1, le=4)


class Export(Base):
    cmd: Literal["EXPORT"]
    format: Literal["html", "csv", "xlsx"] = "html"


Command = Annotated[
    Union[
        FetchBaseTable, ShowTable, AddCalcColumn, MutateCalcColumn, RemoveCalcColumn, Undo, Redo,
        BuildDashboard, BindChartSpec, ConfigureControls, ClarifyIntent, SaveDashboard, OpenDashboard,
        ListDashboards, RenameDashboard, DeleteDashboard, CopyDashboard, Export, RemoveKpiCard, RemoveChart,
    ],
    Field(discriminator="cmd"),
]


class Plan(Base):
    commands: list[Command] = Field(default_factory=list)
    reply: Optional[str] = None
    summary_template: Optional[str] = None
