import pytest
from agent.state import prepare, confirm
from tools.rule_search import load_rules, Rules

inputs = dict(region="A", user_segment="new_user", inquiry_count=10000, budget_cap=5000)


def locked(**changes):
    return confirm(prepare(load_rules(), **(inputs | changes)))


def test_missing_and_miss():
    with pytest.raises(ValueError, match="budget_cap"):
        prepare(load_rules(), region="A", user_segment="new_user", inquiry_count=10)
    for change in [dict(region="C"), dict(user_segment="unknown")]:
        with pytest.raises(ValueError, match="RULE_MISS"):
            locked(**change)


@pytest.mark.parametrize("change", [dict(remote_fee=-1), dict(inquiry_count=True),
    dict(budget_cap=float("nan")), dict(roi_floor=float("inf")), dict(base_conversion=.99)])
def test_invalid(change):
    with pytest.raises(ValueError):
        locked(**change)


def test_snapshot():
    state = locked()
    assert dict(state.sources)["scenarios"] == "scenario_assumption"
    with pytest.raises(ValueError):
        state.task.budget_cap = 100
    raw = state.rules.model_dump()
    raw["segments"][0]["id"] = "REGION_A"
    with pytest.raises(ValueError):
        Rules(**raw)

