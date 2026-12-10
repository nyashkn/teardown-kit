"""The rubric (`weights.toml`) and what may be put over it: a preset, a weights file, `[job_override]`.

The portfolio's own `weights.toml` is the schema and the default: a weights file or preset may set any key it already has and may
add a job to `[job_override]`; anything else is refused, because a weights file that scores silently wrong is worse than none.
"""

from __future__ import annotations

import copy

SECTIONS = (
    "job",
    "item",
    "priority",
    "convergence_label",
    "view",
    "filter",
    "job_override",
)
EFFORTS = ("S", "M", "L")


class WeightsError(ValueError):
    """A weights file or preset the scorer will not use; the message says which key."""


def deep_merge(a: dict, b: dict) -> dict:
    """b over a, nested tables merged."""
    out = copy.deepcopy(a)
    for k, v in b.items():
        out[k] = (
            deep_merge(out[k], v)
            if isinstance(v, dict) and isinstance(out.get(k), dict)
            else copy.deepcopy(v)
        )
    return out


def check(
    w: dict, default: dict, job_ids: set[str], products: list[str], fit_keys: list[str]
) -> dict:
    """Reject unknown keys, a value out of range, an unknown job, product, effort, order or effort mode."""
    for sec in SECTIONS:
        if sec not in w:
            raise WeightsError(f"weights: [{sec}] is missing")
        if sec != "job_override" and (unknown := set(w[sec]) - set(default[sec])):
            raise WeightsError(f"weights: [{sec}] has unknown keys {sorted(unknown)}")
    if not 0 <= w["job"]["pain_share"] <= 1:
        raise WeightsError("weights: [job] pain_share must be 0 to 1")
    for k, v in w["job_override"].items():
        if k not in job_ids or not 0 <= float(v) <= 5:
            raise WeightsError(
                f"weights: [job_override] {k} = {v} is not a job id with a value 0 to 5"
            )
    if not 0 <= w["item"]["e_exponent"] <= 2:
        raise WeightsError("weights: [item] e_exponent must be 0 to 2")
    if w["item"]["effort_mode"] not in ("as-is", "divide", "ignore"):
        raise WeightsError(
            "weights: [item] effort_mode must be as-is, divide or ignore"
        )
    if w["view"]["order_by"] not in ("value", "priority"):
        raise WeightsError("weights: [view] order_by must be value or priority")
    f = w["filter"]
    if not set(f["products"]) <= set(products) or not set(f["effort"]) <= set(EFFORTS):
        raise WeightsError(
            "weights: [filter] products or effort names an unknown value"
        )
    fit_min = w["priority"]["fit_min"]
    if set(fit_min) - set(fit_keys):
        raise WeightsError(
            f"weights: [priority] fit_min names {sorted(set(fit_min) - set(fit_keys))}, not fit parts of portfolio.toml"
        )
    for k in fit_keys:
        if int(fit_min.get(k, 0)) not in (0, 1, 2):
            raise WeightsError(f"weights: [priority] fit_min {k} must be 0, 1 or 2")
    return w
