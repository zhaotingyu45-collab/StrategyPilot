import json
from decimal import Decimal as D
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictStr, model_validator


def decimal(value):
    if type(value) not in (int, float, D) or not D(str(value)).is_finite():
        raise ValueError("必须是有限数字")
    return D(str(value))


Number = Annotated[D, BeforeValidator(decimal)]
Rate = Annotated[Number, Field(ge=0, le=1)]
Positive = Annotated[Number, Field(gt=0)]
Amount = Annotated[Number, Field(ge=0)]
Name = Annotated[StrictStr, Field(pattern=r"^\S+$")]
SegmentName = Literal["new_user", "return_user"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Scenarios(Record):
    conservative: Rate
    neutral: Rate
    optimistic: Rate


class Region(Record):
    id: Name
    region: Name
    base_conversion: Annotated[Rate, Field(lt=1)]
    remote_fee: Positive
    contribution_margin: Amount
    max_subsidy_rate: Rate


class Segment(Record):
    id: Name
    user_segment: SegmentName
    max_merchant_share: Rate
    risk_level: Name


class Grid(Record):
    subsidy_rates: tuple[Rate, ...]
    platform_shares: tuple[Rate, ...]


class Rules(Record):
    version: Annotated[StrictStr, Field(pattern=r"^[0-9]+(\.[0-9]+)+$")]
    data_kind: Literal["synthetic"]
    regions: tuple[Region, ...]
    segments: tuple[Segment, ...]
    candidate_grid: Grid
    scenario_uplifts: Scenarios

    @model_validator(mode="after")
    def check(self):
        grid = self.candidate_grid
        for keys in ([r.id for r in self.regions + self.segments],
                     [r.region for r in self.regions], [s.user_segment for s in self.segments],
                     grid.subsidy_rates, grid.platform_shares):
            if not keys or len(set(keys)) != len(keys):
                raise ValueError("规则键和网格须非空且唯一")
        if len(grid.subsidy_rates) * len(grid.platform_shares) > 36:
            raise ValueError("候选网格超过 36 项")
        if any(r.base_conversion + max(self.scenario_uplifts.model_dump().values()) > 1
               for r in self.regions):
            raise ValueError("默认情景转化超过 1")
        return self


def load_rules():
    path = Path(__file__).resolve().parents[1] / "data/rules.json"
    return Rules(**json.loads(path.read_text(encoding="utf-8-sig"), parse_float=D))


def lookup(rules, region, segment):
    area = next((r for r in rules.regions if r.region == region), None)
    group = next((s for s in rules.segments if s.user_segment == segment), None)
    if not area or not group:
        raise ValueError("RULE_MISS：区域或人群规则未命中")
    return area, group

