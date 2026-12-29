# Uses the C++ engine if it is compiled. If not, it uses the same maths in Python.
import math
import statistics


def py_summarize(v):
    if not v:
        raise ValueError("no values")
    return {
        "count": len(v), "total": sum(v), "mean": sum(v) / len(v),
        "median": statistics.median(v), "min": min(v), "max": max(v),
        "stdev": statistics.stdev(v) if len(v) > 1 else 0.0,
    }


def py_group_sum(keys, v):
    if len(keys) != len(v):
        raise ValueError("keys and values differ in length")
    totals = {}
    for k, x in zip(keys, v):
        totals[k] = totals.get(k, 0.0) + x
    return sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))


def py_linear_fit(y):
    n = len(y)
    if n < 2:
        raise ValueError("need at least two values")
    mx, my = (n - 1) / 2, sum(y) / n
    sxy = sum((i - mx) * (b - my) for i, b in enumerate(y))
    sxx = sum((i - mx) ** 2 for i in range(n))
    syy = sum((b - my) ** 2 for b in y)
    slope = sxy / sxx
    return {"slope": slope, "intercept": my - slope * mx,
            "r2": sxy * sxy / (sxx * syy) if syy > 0 else 1.0}


def py_find_outliers(v, threshold):
    if len(v) < 3:
        return []
    med = statistics.median(v)
    mad = statistics.median(abs(x - med) for x in v)
    if mad == 0:
        return []
    scores = ((i, 0.6745 * (x - med) / mad) for i, x in enumerate(v))
    return [(i, z) for i, z in scores if math.fabs(z) > threshold]


try:
    from ._engine import find_outliers, group_sum, linear_fit, summarize
    BACKEND = "C++"
except ImportError:
    summarize, group_sum = py_summarize, py_group_sum
    linear_fit, find_outliers = py_linear_fit, py_find_outliers
    BACKEND = "Python"
