#!/usr/bin/env python3
"""Assess a pilot from aggregate, customer-neutral JSON data."""

import argparse
import json
import math
import sys


def number(obj, key, minimum=0, maximum=None, integer=False):
    value = obj[key]
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < minimum
            or (maximum is not None and value > maximum)
            or (integer and not isinstance(value, int))):
        raise ValueError(f"{key} must be a {'whole ' if integer else ''}number "
                         f"between {minimum} and {maximum if maximum is not None else 'infinity'}")
    return value


def assess(data):
    """Return scores, dashboards, control exceptions and a decision."""
    tasks = data["tasks"]
    metrics = data["metrics"]
    assumptions = data["assumptions"]
    controls = data["controls"]
    thresholds = data["scale_thresholds"]
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("tasks must be a non-empty list")

    weights = assumptions["score_weights"]
    dimensions = ("value", "feasibility", "recurrence", "risk")
    weight_values = {key: number(weights, key) for key in dimensions}
    total_weight = sum(weight_values.values())
    if not math.isfinite(total_weight) or total_weight <= 0:
        raise ValueError("score weights must have a finite positive sum")

    max_risk = number(controls, "max_task_risk", 1, 5, integer=True)
    max_units = number(controls, "max_consumption_units")
    max_cost = number(controls, "max_total_cost")
    require_review = controls["require_human_review"]
    allowed = controls["allowed_data_classes"]
    if not isinstance(require_review, bool):
        raise ValueError("require_human_review must be a boolean")
    if not isinstance(allowed, list) or not allowed or any(
            not isinstance(item, str) or not item.strip() for item in allowed):
        raise ValueError("allowed_data_classes must be a non-empty list of strings")

    scores = []
    exceptions = []
    selected_count = 0
    names = set()
    for task in tasks:
        name = task["name"]
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("task names must be non-empty and unique")
        names.add(name)
        ratings = {key: number(task, key, 1, 5, integer=True) for key in dimensions}
        selected = task["selected"]
        review = task["human_review"]
        data_class = task["data_class"]
        if not isinstance(selected, bool) or not isinstance(review, bool):
            raise ValueError("selected and human_review must be booleans")
        if not isinstance(data_class, str) or not data_class.strip():
            raise ValueError("data_class must be a non-empty string")
        score = sum((weight_values[key] / total_weight)
                    * (6 - ratings[key] if key == "risk" else ratings[key])
                    for key in dimensions)
        scores.append({"name": name, "score_out_of_5": score, "ratings": ratings,
                       "selected": selected})
        if selected:
            selected_count += 1
            for failed, code in (
                    (ratings["risk"] > max_risk, "task_risk_exceeded"),
                    (data_class not in allowed, "data_class_not_allowed"),
                    (require_review and not review, "human_review_required")):
                if failed:
                    exceptions.append({"type": "safety", "code": code, "task": name})

    eligible = number(metrics, "eligible_participants", 0, integer=True)
    active = number(metrics, "active_participants", 0, integer=True)
    attempts = number(metrics, "attempts", 0, integer=True)
    successes = number(metrics, "successful_attempts", 0, integer=True)
    baseline_hours = number(metrics, "baseline_hours")
    assisted_hours = number(metrics, "assisted_hours")
    baseline_quality = number(metrics, "baseline_quality_rate", 0, 1)
    pilot_quality = number(metrics, "pilot_quality_rate", 0, 1)
    units = number(metrics, "consumption_units")
    if active > eligible or successes > attempts:
        raise ValueError("active participants and successes cannot exceed their totals")
    if attempts == 0 and (successes or baseline_hours or assisted_hours or units):
        raise ValueError("zero attempts cannot have successes, hours, or consumption")

    unit_cost = number(assumptions, "cost_per_unit")
    hourly_value = number(assumptions, "value_per_hour")
    fixed_cost = number(assumptions, "fixed_cost")
    adoption_target = number(thresholds, "min_adoption_rate", 0, 1)
    success_target = number(thresholds, "min_success_rate", 0, 1)
    quality_target = number(thresholds, "min_quality_rate", 0, 1)
    minimum_attempts = number(thresholds, "min_attempts", 1, integer=True)

    adoption = active / eligible if eligible else None
    success = successes / attempts if attempts else None
    saved_hours = baseline_hours - assisted_hours
    variable_cost = units * unit_cost
    total_cost = variable_cost + fixed_cost
    gross_value = saved_hours * hourly_value
    net_value = gross_value - total_cost
    if not all(math.isfinite(value) for value in (saved_hours, variable_cost, total_cost,
                                                   gross_value, net_value)):
        raise ValueError("calculated values must be finite")
    if units > max_units:
        exceptions.append({"type": "usage", "code": "consumption_limit_exceeded"})
    if total_cost > max_cost:
        exceptions.append({"type": "usage", "code": "cost_limit_exceeded"})

    reasons = []
    if not selected_count:
        reasons.append("no_tasks_selected")
    if attempts < minimum_attempts:
        reasons.append("insufficient_attempts")
    if adoption is None or adoption < adoption_target:
        reasons.append("adoption_below_target_or_unavailable")
    if success is None or success < success_target:
        reasons.append("success_below_target_or_unavailable")
    if pilot_quality < quality_target or pilot_quality < baseline_quality:
        reasons.append("quality_below_target_or_baseline")
    if net_value <= 0:
        reasons.append("net_value_not_positive")
    decision = "stop" if exceptions else "refine" if reasons else "scale"
    next_steps = {
        "stop": [
            "Pause affected usage and investigate each control exception.",
            "Remediate controls and reassess before resuming the pilot.",
        ],
        "refine": [
            "Address the listed decision reasons and repeat measurement against the same baseline.",
            "Reassess controls and economics before expanding usage.",
        ],
        "scale": [
            "Prioritize selected tasks for a staged rollout using the candidate scores.",
            "Carry the pilot controls and thresholds into the rollout and monitor outcomes and costs.",
            "Review exceptions and results at each stage before expanding further.",
        ],
    }
    return {
        "candidate_scores": sorted(scores, key=lambda score: -score["score_out_of_5"]),
        "adoption_and_outcomes": {
            "eligible_participants": eligible, "active_participants": active,
            "adoption_rate": adoption, "attempts": attempts, "successful_attempts": successes,
            "success_rate": success, "baseline_hours": baseline_hours,
            "assisted_hours": assisted_hours, "hours_saved": saved_hours,
            "baseline_quality_rate": baseline_quality, "pilot_quality_rate": pilot_quality,
            "quality_change": pilot_quality - baseline_quality,
        },
        "cost_and_value": {
            "consumption_units": units, "variable_cost": variable_cost, "fixed_cost": fixed_cost,
            "total_cost": total_cost, "gross_time_value": gross_value, "net_value": net_value,
        },
        "assumptions": assumptions,
        "controls": controls,
        "scale_thresholds": thresholds,
        "exceptions": exceptions,
        "recommendation": {"decision": decision, "reasons": reasons,
                           "exception_codes": [item["code"] for item in exceptions],
                           "next_steps": next_steps[decision]},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="path to a pilot JSON file")
    args = parser.parse_args()
    try:
        with open(args.input, encoding="utf-8") as file:
            data = json.load(file)
        report = assess(data)
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        print(f"Invalid pilot input: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
