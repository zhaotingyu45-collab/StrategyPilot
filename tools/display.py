from decimal import Decimal as D, ROUND_HALF_UP
from fractions import Fraction as Q

def fmt(x, scale=1, suffix=""):
    if x is None:
        return "未定义"
    x = Q(x) * scale
    value = D(x.numerator) / D(x.denominator)
    return f"{value.quantize(D('.01'), rounding=ROUND_HALF_UP):,.2f}{suffix}"


def pct(x):
    return fmt(x, 100, "%")


def required(info):
    if not info["reachable"]:
        return "不可达"
    return ("> " if info["exclusive"] else "≥ ") + fmt(info["min_uplift"], 100, " pp")


