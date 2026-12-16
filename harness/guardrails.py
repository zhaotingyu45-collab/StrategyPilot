from typing import Literal
from pydantic import BaseModel, ConfigDict, model_validator

from tools.rule_search import lookup
from tools.candidate_generator import candidates
from tools.simulator import simulate
from tools.validator import validate
from tools.comparator import rank


class Final(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["proposal", "analysis_complete", "needs_clarification",
                    "no_feasible_solution", "incomplete"]
    recommended_result_id: str | None
    alternative_result_ids: list[str]
    rule_ids: list[str]
    reason: str
    risks: list[str]
    next_steps: list[str]
    questions: list[str]

    @model_validator(mode="after")
    def check(self):
        if self.status == "proposal":
            if not self.recommended_result_id or not self.reason.strip():
                raise ValueError("缺少推荐或依据")
        elif self.recommended_result_id is not None or self.alternative_result_ids:
            raise ValueError("此状态禁止推荐")
        if self.status == "needs_clarification" and not any(x.strip() for x in self.questions):
            raise ValueError("缺少追问")
        return self


def verify(state, reg, proposal, analysis, rules_seen):
    if reg.state != state:
        raise ValueError("VERSION_MISMATCH")
    status = proposal.status
    if status in ("incomplete", "needs_clarification"):
        return status
    t = state.task
    ids = [x.id for x in lookup(state.rules, t.region, t.user_segment)]
    if not rules_seen or sorted(ids) != sorted(proposal.rule_ids):
        raise ValueError("RULE_EVIDENCE_REQUIRED")
    grid = candidates(state)
    if analysis:
        from tools.simulator import threshold
        from tools.registry import wire
        for key, observed in analysis.items():
            if key not in grid or observed != wire(dict(break_even=threshold(t,grid[key],0),
                                                       target=threshold(t,grid[key],t.roi_floor))):
                raise ValueError("ANALYSIS_MISMATCH")
    if t.task_type == "analysis":
        if status != "analysis_complete" or not analysis or not analysis.keys() <= grid.keys():
            raise ValueError("ANALYSIS_REQUIRED")
        return status
    if status == "analysis_complete":
        raise ValueError("WRONG_TASK_TYPE")
    checked = {}
    for rid, row in reg.results.items():
        key = row["candidate_id"]
        if key not in grid or rid != "R-" + key or reg.pool.get(key) != grid[key]:
            raise ValueError("INVALID_RESULT_BINDING")
        candidate = grid[key]
        checked[rid] = dict(candidate_id=key, simulation=simulate(t, candidate),
                            validation=validate(state, candidate))
        if row["simulation"] != checked[rid]["simulation"]:
            raise ValueError("SIMULATION_MISMATCH")
    order = rank(t, checked)
    if status == "no_feasible_solution":
        if set(checked) != {"R-"+k for k in grid} or not reg.enumerated:
            raise ValueError("GRID_INCOMPLETE")
        if order:
            raise ValueError("FEASIBLE_RESULTS_EXIST")
        return status
    selection = [proposal.recommended_result_id, *proposal.alternative_result_ids]
    if not order or selection[0] != order[0] or len(set(selection)) != len(selection):
        raise ValueError("INVALID_RECOMMENDATION_OR_RANK")
    for rid in selection:
        if rid not in order or reg.results[rid] != checked[rid]:
            raise ValueError("UNVERIFIED_RESULT")
    return "pending_review"

