from fractions import Fraction as Q
from tools.rule_search import lookup


def validate(state, candidate):
    """Recompute constraints from locked inputs without trusting simulator output."""
    t = state.task
    area, group = lookup(state.rules, t.region, t.user_segment)
    grid = state.rules.candidate_grid
    s, p = Q(candidate.subsidy_rate), Q(candidate.platform_share)
    errors = []
    if s not in grid.subsidy_rates or not 0 < s <= area.max_subsidy_rate:
        errors.append("补贴率不合规")
    if p not in grid.platform_shares or 1 - p > group.max_merchant_share:
        errors.append("共担比例不合规")
    failures = {}
    for name, d in t.scenarios.model_dump().items():
        reasons = errors.copy()
        conversion = Q(t.base_conversion) + Q(d)
        spend = t.inquiry_count * Q(t.remote_fee) * s * p * conversion
        if conversion > 1:
            reasons.append("转化超过 1")
        if spend > t.budget_cap:
            reasons.append("超预算")
        if spend <= 0:
            reasons.append("ROI 未定义")
        elif t.inquiry_count * Q(d) * Q(t.contribution_margin) < (1 + Q(t.roi_floor)) * spend:
            reasons.append("ROI 未达标")
        if t.min_uplift is not None and d < t.min_uplift:
            reasons.append("提升不足")
        if reasons:
            failures[name] = reasons
    return dict(passed=not failures, failures=failures)

