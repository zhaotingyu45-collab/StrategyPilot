"""Independent Decimal oracle for synthetic benchmark v1.0. No production imports."""
from decimal import Decimal as D
from itertools import product

REGIONS = {"A": ("0.0541",120,120,30), "B": ("0.08",80,90,20)}
SEGMENTS = {"new_user": ("SEGMENT_NEW",50), "return_user": ("SEGMENT_RETURN",60)}
SCENARIOS = dict(conservative="0.005",neutral="0.01",optimistic="0.02")


def reference(fields):
    if any(k not in fields for k in ("region","user_segment","budget_cap","inquiry_count")):
        return "needs_clarification", [], {}
    region,segment = fields["region"],fields["user_segment"]
    if region not in REGIONS or segment not in SEGMENTS:
        return "RULE_MISS", [], {}
    base,fee,margin,cap = REGIONS[region]
    seg_id,share_min = SEGMENTS[segment]
    n = fields["inquiry_count"]
    floor = D(str(fields.get("roi_floor",0.2)))
    minimum = D(str(fields.get("min_uplift",0)))
    grid = {}
    for i,(s,p) in enumerate(product(range(5,31,5),range(50,101,10))):
        if s>cap or p<share_min:
            continue
        k = D(fee*s*p)/10000
        rows = {}
        legal = True
        for name,delta in SCENARIOS.items():
            extra = n*D(delta)
            orders = n*D(base)+extra
            cost = k*orders
            net = extra*margin-cost
            legal &= (cost<=fields["budget_cap"] and net>=cost*floor and D(delta)>=minimum)
            rows[name] = dict(orders=orders,incremental_orders=extra,platform_cost=cost,
                              merchant_cost=orders*(D(fee*s)/100-k),net_profit=net,roi=net/cost)
        grid[f"C{i:02}"] = dict(passed=legal,rows=rows)
    feasible = any(v["passed"] for v in grid.values())
    status = "pending_review" if feasible else "no_feasible_solution"
    if fields.get("task_type")=="analysis":
        status = "analysis_complete"
    return status, ["REGION_"+region,seg_id], grid

