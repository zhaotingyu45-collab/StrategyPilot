from dataclasses import dataclass
from decimal import Decimal
from itertools import product
from tools.rule_search import lookup


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    subsidy_rate: Decimal
    platform_share: Decimal


def candidates(state, subsidy_rates=None, platform_shares=None):
    task = state.task
    region, segment = lookup(state.rules, task.region, task.user_segment)
    grid = state.rules.candidate_grid
    for subset, allowed in [(subsidy_rates, grid.subsidy_rates),
                            (platform_shares, grid.platform_shares)]:
        if subset is not None and (not subset or not set(subset) <= set(allowed)):
            raise ValueError("筛选参数必须为规则网格的非空子集")
    result = {}
    for index, (s, p) in enumerate(product(grid.subsidy_rates, grid.platform_shares)):
        if not 0 < s <= region.max_subsidy_rate or 1 - p > segment.max_merchant_share:
            continue
        if subsidy_rates and s not in subsidy_rates or platform_shares and p not in platform_shares:
            continue
        key = f"{state.run_id}-v{state.constraint_version}-C{index:02}"
        result[key] = Candidate(key, s, p)
    return result

