"""The data definition the model answers with (PROJECT.md section 22).

The model only DESCRIBES the data (what is measured, in which unit, over which range or categories); data_synth/generate.py
makes the numbers.  One spec per widget family, picked by `kind`; every spec carries `confidence` (0-1) and `assumptions`.
"""
from typing import Annotated, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

METRIC_ID = r"^[a-z][a-z0-9_]*$"          # snake_case: shared by widgets that show the same quantity
Trend = Literal["up", "down", "flat", "seasonal"]
Granularity = Literal["hour", "day", "week", "month", "quarter", "year"]


class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric_id: str = Field(min_length=1, max_length=64, pattern=METRIC_ID)
    confidence: float = Field(ge=0, le=1)
    assumptions: str = Field(default="", max_length=400)


def _unique(names, what):
    if len({n.strip().lower() for n in names}) != len(names):
        raise ValueError(f"{what} must be unique")


class _Range(_Spec):
    value_min: float
    value_max: float

    @model_validator(mode="after")
    def _ordered(self):
        if not self.value_min < self.value_max:
            raise ValueError("value_min must be below value_max")
        return self


class KpiSpec(_Range):
    kind: Literal["kpi"] = "kpi"
    metric_name: str = Field(min_length=1, max_length=80)
    unit: str = Field(default="", max_length=20)
    change_pct_range: List[float] = Field(default_factory=lambda: [-5.0, 5.0], min_length=2, max_length=2)

    @model_validator(mode="after")
    def _change_ordered(self):
        lo, hi = self.change_pct_range
        if lo > hi:
            raise ValueError("change_pct_range must be [low, high]")
        return self


class TimeAxis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    granularity: Granularity
    count: int = Field(ge=2, le=60)


class SeriesSpec(_Range):
    kind: Literal["series"] = "series"
    chart: Literal["bar", "line"]
    metric_name: str = Field(min_length=1, max_length=80)
    unit: str = Field(default="", max_length=20)
    categories: Optional[List[str]] = Field(default=None, min_length=2, max_length=60)
    time_axis: Optional[TimeAxis] = None
    trend: Trend = "flat"

    @model_validator(mode="after")
    def _one_axis(self):
        if (self.categories is None) == (self.time_axis is None):
            raise ValueError("give either categories or time_axis, not both")
        if self.categories:
            _unique(self.categories, "categories")
        return self


class DonutSpec(_Spec):
    kind: Literal["donut"] = "donut"
    metric_name: str = Field(min_length=1, max_length=80)
    segments: List[str] = Field(min_length=2, max_length=12)
    unit: str = Field(default="%", max_length=20)

    @model_validator(mode="after")
    def _segments_unique(self):
        _unique(self.segments, "segments")
        return self


class TableColumn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    type: Literal["text", "number", "percent", "currency", "date"]
    unit: Optional[str] = Field(default=None, max_length=20)


class TableSpec(_Spec):
    kind: Literal["table"] = "table"
    metric_name: str = Field(default="", max_length=80)
    columns: List[TableColumn] = Field(min_length=1, max_length=12)
    row_count: int = Field(ge=1, le=50)

    @model_validator(mode="after")
    def _columns_unique(self):
        _unique([c.name for c in self.columns], "column names")
        return self


Spec = Annotated[Union[KpiSpec, SeriesSpec, DonutSpec, TableSpec], Field(discriminator="kind")]


class WidgetMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    widget_id: str
    spec: Spec


class PageMapping(BaseModel):
    """The model's whole answer for one design: one domain for the page, one spec per data widget (decorative widgets
    such as headers, navigation or images are left out)."""
    model_config = ConfigDict(extra="forbid")
    domain: str = Field(min_length=1, max_length=80)
    widgets: List[WidgetMapping]

    @model_validator(mode="after")
    def _one_spec_per_widget(self):
        ids = [w.widget_id for w in self.widgets]
        if len(set(ids)) != len(ids):
            raise ValueError("each widget_id may appear only once")
        return self
