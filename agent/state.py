from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, StrictInt, model_validator

from tools.rule_search import (Amount, D, Name, Number, Positive, Rate, Record,
                               Rules, Scenarios, SegmentName, lookup)


class TaskSpec(Record):
    region: Name
    user_segment: SegmentName
    inquiry_count: Annotated[StrictInt, Field(gt=0)]
    base_conversion: Annotated[Rate, Field(lt=1)]
    remote_fee: Positive
    contribution_margin: Amount
    budget_cap: Amount
    roi_floor: Number
    min_uplift: Amount | None
    objective: Literal["max_net_profit", "min_platform_cost"]
    task_type: Literal["strategy", "analysis"]
    scenarios: Scenarios
    allowed_subsidy_rates: tuple[Rate, ...]
    allowed_platform_shares: tuple[Rate, ...]
    risk_note: str

    @model_validator(mode="after")
    def check(self):
        if any(self.base_conversion + d > 1 for d in self.scenarios.model_dump().values()):
            raise ValueError("情景转化超过 1")
        return self


class Draft(Record):
    task: TaskSpec
    rules: Rules
    sources: tuple[tuple[str, str], ...]


class Locked(Draft):
    run_id: str
    constraint_version: int


def prepare(rules, **inputs):
    for key in ("region", "user_segment", "inquiry_count", "budget_cap"):
        if inputs.get(key) is None:
            raise ValueError(f"需要补充 {key}")
    area, _ = lookup(rules, inputs["region"], inputs["user_segment"])
    defaults = dict(base_conversion=area.base_conversion, remote_fee=area.remote_fee,
                    contribution_margin=area.contribution_margin, roi_floor=D(".2"),
                    min_uplift=None, objective="max_net_profit", task_type="strategy",
                    scenarios=rules.scenario_uplifts, risk_note="")
    task = TaskSpec(**(defaults | inputs),
                    allowed_subsidy_rates=rules.candidate_grid.subsidy_rates,
                    allowed_platform_shares=rules.candidate_grid.platform_shares)
    sources = tuple((k, "user" if k in inputs else
                     "scenario_assumption" if k == "scenarios" else "rule_default")
                    for k in task.model_dump())
    return Draft(task=task, rules=rules, sources=sources)


def confirm(draft, previous=None):
    return Locked(**draft.model_dump(), run_id=uuid4().hex,
                  constraint_version=previous.constraint_version + 1 if previous else 1)

