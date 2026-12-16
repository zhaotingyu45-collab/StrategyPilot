"""Per-run business tool boundary. No model or workflow is invoked here."""
from decimal import Decimal
from fractions import Fraction
from typing import Annotated

from pydantic import Field, StrictStr, ValidationError
from agent.state import Locked
from tools.rule_search import Record, Rate, lookup
from tools.candidate_generator import candidates
from tools.simulator import simulate, threshold
from tools.validator import validate
from tools.comparator import rank

Ids = Annotated[list[StrictStr], Field(strict=True, min_length=1, max_length=36)]
Rates = Annotated[list[Rate], Field(strict=True, min_length=1, max_length=36)]


class Filters(Record):
    subsidy_rates: Rates = Field(default_factory=list)
    platform_shares: Rates = Field(default_factory=list)


class CandidateIds(Record):
    candidate_ids: Ids


class ResultIds(Record):
    result_ids: Ids


TOOLS = {
    "get_rules": (Record, "读取已确认任务的区域、人群和规则快照"),
    "enumerate_candidates": (Filters, "枚举合法候选，可限定网格子集"),
    "simulate_strategy": (CandidateIds, "测算已生成候选的全部情景"),
    "validate_strategy": (ResultIds, "独立复算已测算结果的约束"),
    "compare_strategies": (ResultIds, "按目标排列已校验的合规结果"),
    "calculate_break_even": (CandidateIds, "反推盈亏平衡和目标 ROI 所需提升"),
}


def schemas():
    items = []
    for name, (model, description) in TOOLS.items():
        params = model.model_json_schema()
        if model is Filters:
            for prop in params["properties"].values():
                prop["items"] = {"type": "number", "minimum": 0, "maximum": 1}
        items.append(dict(type="function", function=dict(name=name, description=description,
                                                       parameters=params)))
    return items


def wire(value):
    if isinstance(value, Fraction):
        return str(Decimal(value.numerator) / Decimal(value.denominator))
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (tuple, list)):
        return [wire(v) for v in value]
    if isinstance(value, dict):
        return {k: wire(v) for k, v in value.items()}
    return value


class Registry:
    def __init__(self, state: Locked):
        if not isinstance(state, Locked):
            raise ValueError("请先确认参数")
        self.state = state
        self.pool = {}
        self.enumerated = False
        self.results = {}

    def call(self, name, arguments):
        try:
            if name not in TOOLS:
                raise ValueError("未知工具")
            args = TOOLS[name][0].model_validate(arguments)
            data = self.execute(name, args)
            return dict(status="success", data=wire(data), error_code=None, message="完成")
        except (ValueError, KeyError) as exc:
            code = "PRECONDITION_FAILED" if isinstance(exc, KeyError) else "INVALID_ARGUMENT"
            if str(exc).startswith("RULE_MISS"):
                code = "RULE_MISS"
            message = str(exc)
            if isinstance(exc, ValidationError):
                message = str(exc.errors(include_input=False, include_url=False, include_context=False))
            return dict(status="error", data=None, error_code=code, message=message)

    def execute(self, name, args):
        state = self.state
        t = state.task
        if name == "get_rules":
            area, group = lookup(state.rules, t.region, t.user_segment)
            return dict(rule_ids=[area.id, group.id], version=state.rules.version,
                        region=area.model_dump(), segment=group.model_dump(),
                        grid=state.rules.candidate_grid.model_dump(),
                        scenarios=state.rules.scenario_uplifts.model_dump())
        if name == "enumerate_candidates":
            found = candidates(state, **args.model_dump(exclude_unset=True))
            self.enumerated = True
            self.pool.update(found)
            return [vars(c).copy() for c in found.values()]
        if isinstance(args, CandidateIds):
            if not self.pool.keys() >= set(args.candidate_ids):
                raise KeyError("请先枚举当前版本的候选")
            selected = [self.pool[k] for k in dict.fromkeys(args.candidate_ids)]
            if name == "calculate_break_even":
                return {c.candidate_id: dict(break_even=threshold(t, c, 0),
                                             target=threshold(t, c, t.roi_floor)) for c in selected}
            rows = {}
            for c in selected:
                rid = "R-" + c.candidate_id
                rows[rid] = self.results.setdefault(rid, dict(candidate_id=c.candidate_id,
                                                              simulation=simulate(t, c)))
            return rows
        if not self.results.keys() >= set(args.result_ids):
            raise KeyError("请先测算当前版本的候选")
        rows = {k: self.results[k] for k in args.result_ids}
        if name == "validate_strategy":
            for row in rows.values():
                row["validation"] = validate(state, self.pool[row["candidate_id"]])
            return {k: v["validation"] for k, v in rows.items()}
        if any("validation" not in row for row in rows.values()):
            raise KeyError("请先校验全部待比较结果")
        order = rank(t, rows)
        return dict(ranked_result_ids=order, has_feasible=bool(order))


