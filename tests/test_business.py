from decimal import Decimal as D
from fractions import Fraction as Q
import pytest
from tests.test_state import locked
from tools.candidate_generator import Candidate, candidates
from tools.simulator import simulate, threshold
from tools.validator import validate
from tools.comparator import rank

sample = Candidate("sample", D(".10"), D(".60"))


def test_prd():
    state = locked()
    result = simulate(state.task, sample)
    assert result["user_subsidy"] == 12
    assert result["platform_subsidy"] == D("7.2")
    assert result["merchant_subsidy"] == D("4.8")
    for row, orders, cost, net in zip(result["scenarios"].values(), [50, 100, 200],
                                      ["4255.2", "4615.2", "5335.2"],
                                      ["1744.8", "7384.8", "18664.8"], strict=True):
        assert row["incremental_orders"] == orders
        assert row["platform_cost"] == D(cost)
        assert row["net_profit"] == D(net)
        assert row["roi"] == Q(net) / Q(cost)
    assert validate(state, sample) == dict(passed=False, failures={"optimistic": ["超预算"]})


def test_zero():
    state = locked(budget_cap=0)
    zero = Candidate("baseline", D(0), D(1))
    assert simulate(state.task, zero)["scenarios"]["neutral"]["roi"] is None
    assert not threshold(state.task, zero, 0)["reachable"]
    assert not any(validate(state, c)["passed"] for c in candidates(state).values())


@pytest.mark.parametrize("region,segment,count", [("A","new_user",36), ("A","return_user",30),
                                                ("B","new_user",24), ("B","return_user",20)])
def test_grid(region, segment, count):
    state = locked(region=region, user_segment=segment)
    assert len(candidates(state)) == count
    with pytest.raises(ValueError):
        candidates(state, [D(".123")])


def test_illegal():
    state = locked(region="B", user_segment="return_user")
    for s, p in [(".25", ".6"), (".05", ".5")]:
        assert not validate(state, Candidate("bad", D(s), D(p)))["passed"]


def test_boundaries():
    assert validate(locked(budget_cap=D("5335.20")), sample)["passed"]
    assert not validate(locked(budget_cap=D("5335.1999")), sample)["passed"]
    assert not validate(locked(min_uplift=.006, budget_cap=6000), sample)["passed"]
    assert threshold(locked().task, sample, 0)["min_uplift"] == Q("7.2") * Q(".0541") / Q("112.8")
    assert threshold(locked().task, sample, D(".2"))["min_uplift"] == Q("8.64") * Q(".0541") / Q("111.36")
    assert not threshold(locked(budget_cap=1).task, sample, 0)["reachable"]
    assert not threshold(locked(contribution_margin=5).task, sample, 0)["reachable"]
    assert threshold(locked(base_conversion=0).task, sample, 0)["exclusive"]
    assert threshold(locked(contribution_margin=0).task, sample, -1)["reachable"]


@pytest.mark.parametrize("objective", ["max_net_profit", "min_platform_cost"])
def test_sort(objective):
    state = locked(objective=objective)
    rows = {k:dict(candidate_id=k, simulation=simulate(state.task,c), validation=validate(state,c))
            for k,c in reversed(candidates(state).items())}
    keys = rank(state.task, rows)
    assert keys[0].endswith("C00")
    assert all(rows[k]["validation"]["passed"] for k in keys)
    assert keys == sorted(keys, key=lambda k:(rows[k]["simulation"]["platform_subsidy"], k))

