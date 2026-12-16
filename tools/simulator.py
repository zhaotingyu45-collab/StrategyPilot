from fractions import Fraction as Q


def simulate(task, candidate):
    s, p = map(Q, (candidate.subsidy_rate, candidate.platform_share))
    if not (0 <= s <= 1 and 0 <= p <= 1):
        raise ValueError("补贴率、承担比例必须在 [0,1]")
    subsidy = Q(task.remote_fee) * s
    platform = subsidy * p
    merchant = subsidy - platform
    rows = {}
    for name, uplift in task.scenarios.model_dump().items():
        d = Q(uplift)
        conversion = Q(task.base_conversion) + d
        if conversion > 1:
            raise ValueError("情景转化超过 1")
        orders = task.inquiry_count * conversion
        extra = task.inquiry_count * d
        cost = orders * platform
        gross = extra * Q(task.contribution_margin)
        net = gross - cost
        rows[name] = dict(uplift=d, conversion=conversion, orders=orders,
                          incremental_orders=extra, platform_cost=cost,
                          merchant_cost=orders * merchant, incremental_margin=gross,
                          net_profit=net, roi=net / cost if cost else None)
    return dict(user_subsidy=subsidy, platform_subsidy=platform,
                merchant_subsidy=merchant, scenarios=rows)


def threshold(task, candidate, target):
    """Solve ROI and budget inequalities exactly. ROI needs strictly positive cost."""
    k = Q(task.remote_fee) * Q(candidate.subsidy_rate) * Q(candidate.platform_share)
    base = Q(task.base_conversion)
    price = (1 + Q(target)) * k
    slope = Q(task.contribution_margin) - price
    rhs = price * base
    lower = max(Q(0), rhs / slope) if slope > 0 else Q(0)
    upper = 1 - base
    if slope < 0:
        upper = min(upper, rhs / slope)
    if k:
        upper = min(upper, Q(task.budget_cap) / (task.inquiry_count * k) - base)
    feasible = bool(k and slope * lower >= rhs and lower <= upper and base + upper > 0)
    return dict(reachable=feasible, min_uplift=lower if feasible else None,
                exclusive=feasible and base + lower == 0)

