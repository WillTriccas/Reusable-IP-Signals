#!/usr/bin/env python3
"""Assess a data-center-exit inventory using transparent, illustrative rules."""

import argparse
import json
import math
import sys
from collections import Counter


METRICS = ("vcpu", "memory_gb", "storage_gb")
LOCATIONS = ("on_prem", "cloud", "colocation")


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _references(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list")
    result = [_text(item, label) for item in value]
    if len(result) != len(set(result)):
        raise ValueError(f"{label} must not contain duplicates")
    return result


def validate(inventory):
    if not isinstance(inventory, dict):
        raise ValueError("inventory must be an object")
    for key in ("infrastructure", "applications"):
        if not isinstance(inventory.get(key), list):
            raise ValueError(f"{key} must be a list")

    infrastructure = {}
    for item in inventory["infrastructure"]:
        if not isinstance(item, dict):
            raise ValueError("infrastructure entries must be objects")
        identifier = _text(item.get("id"), "infrastructure id")
        if identifier in infrastructure:
            raise ValueError(f"duplicate infrastructure id: {identifier}")
        if item.get("location") not in LOCATIONS:
            raise ValueError(f"{identifier}: invalid location")
        for metric in METRICS:
            value = item.get(metric)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{identifier}: {metric} must be a finite non-negative number")
        infrastructure[identifier] = item

    applications = {}
    for app in inventory["applications"]:
        if not isinstance(app, dict):
            raise ValueError("application entries must be objects")
        identifier = _text(app.get("id"), "application id")
        if identifier in applications:
            raise ValueError(f"duplicate application id: {identifier}")
        _text(app.get("name"), f"{identifier}: name")
        if app.get("lifecycle") not in ("active", "retire"):
            raise ValueError(f"{identifier}: lifecycle must be active or retire")
        for key in ("cloud_ready", "modernize", "on_prem_required", "colocation_ready"):
            if not isinstance(app.get(key), bool):
                raise ValueError(f"{identifier}: {key} must be a boolean")
        for ref in _references(app.get("infrastructure"), f"{identifier}: infrastructure"):
            if ref not in infrastructure:
                raise ValueError(f"{identifier}: unknown infrastructure {ref}")
        if not app["infrastructure"]:
            raise ValueError(f"{identifier}: infrastructure must not be empty")
        _references(app.get("dependencies"), f"{identifier}: dependencies")
        applications[identifier] = app

    for identifier, app in applications.items():
        for ref in app["dependencies"]:
            if ref not in applications:
                raise ValueError(f"{identifier}: unknown dependency {ref}")
            if ref == identifier:
                raise ValueError(f"{identifier}: self-dependency is not allowed")
    return infrastructure, applications


def decide(app):
    retirement = app["lifecycle"] == "retire"
    restricted = app["on_prem_required"]
    cloud = app["cloud_ready"] and not restricted and not retirement
    colo = app["colocation_ready"] and not restricted and not retirement
    options = [
        {"path": "retire", "eligible": retirement,
         "reason": "Marked for retirement." if retirement else "Application is active."},
        {"path": "modernize", "eligible": cloud and app["modernize"],
         "reason": "Cloud-ready and modernization is requested." if cloud and app["modernize"] else
                   "Requires an active, cloud-ready workload without an on-premises constraint and a modernization preference."},
        {"path": "migrate_cloud", "eligible": cloud,
         "reason": "Active, cloud-ready workload without an on-premises constraint." if cloud else
                   "Requires an active, cloud-ready workload without an on-premises constraint."},
        {"path": "migrate_colocation", "eligible": colo,
         "reason": "Active workload is suitable for colocation without an on-premises constraint." if colo else
                   "Requires an active workload suitable for colocation without an on-premises constraint."},
        {"path": "retain", "eligible": not retirement,
         "reason": "Keep the active workload in its current hosting pending further assessment." if not retirement else
                   "Workload is marked for retirement."},
    ]
    if retirement:
        selected = "retire"
        reason = "Inventory marks the application for retirement."
    elif restricted:
        selected = "retain"
        reason = "An on-premises constraint prevents exit."
    elif cloud and app["modernize"]:
        selected = "modernize"
        reason = "Cloud-ready and identified as a modernization candidate."
    elif cloud:
        selected = "migrate_cloud"
        reason = "Cloud-ready without a modernization preference."
    elif colo:
        selected = "migrate_colocation"
        reason = "Not cloud-ready, but suitable for colocation."
    else:
        selected = "retain"
        reason = "Neither cloud nor colocation readiness is established."
    return {"id": app["id"], "name": app["name"], "path": selected,
            "reason": reason,
            "evidence": {key: app[key] for key in
                         ("lifecycle", "cloud_ready", "modernize", "on_prem_required", "colocation_ready")},
            "options": options}


def assess(inventory):
    infrastructure, applications = validate(inventory)
    decisions = [decide(app) for app in applications.values()]
    for decision in decisions:
        decision["infrastructure"] = [
            {"id": ref, "location": infrastructure[ref]["location"]}
            for ref in applications[decision["id"]]["infrastructure"]
        ]
    paths = {decision["id"]: decision["path"] for decision in decisions}
    assigned = {ref for app in applications.values() for ref in app["infrastructure"]}
    retained = {ref for app in applications.values() if paths[app["id"]] == "retain"
                for ref in app["infrastructure"] if infrastructure[ref]["location"] == "on_prem"}
    unassigned = {ref for ref, item in infrastructure.items()
                  if item["location"] == "on_prem" and ref not in assigned}

    def footprint(refs):
        return {"infrastructure_ids": sorted(refs),
                "totals": {metric: sum(infrastructure[ref][metric] for ref in refs)
                           for metric in METRICS}}

    dependencies = []
    for app in applications.values():
        for target in app["dependencies"]:
            source_path, target_path = paths[app["id"]], paths[target]
            if source_path != "retire" and target_path == "retire":
                concern = "Active workload depends on a retirement candidate; validate replacement or sequencing."
            elif source_path != target_path:
                concern = "Different paths require connectivity and sequencing assessment."
            else:
                concern = "Validate connectivity and sequencing within the selected path."
            dependencies.append({"from": app["id"], "to": target,
                                 "from_path": source_path, "to_path": target_path,
                                 "concern": concern})

    return {
        "decisions": decisions,
        "path_counts": dict(sorted(Counter(paths.values()).items())),
        "residual_on_prem": footprint(retained),
        "unassigned_on_prem": footprint(unassigned),
        "dependencies": dependencies,
        "assumptions": [
            "Recommendations are indicative; validate readiness, costs, risks, compliance and dependencies with owners.",
            "Residual footprint counts each on-premises infrastructure item used by a retained workload once, at its full capacity.",
            "Unassigned on-premises infrastructure is reported separately as an unknown, not assumed removable.",
            "Migration, modernization and retirement are assumed complete; transitional capacity is not estimated.",
            "Colocation is treated as an exit destination, not residual on-premises capacity.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", help="Path to JSON application and infrastructure inventory")
    parser.add_argument("-o", "--output", help="Write the decision report to this path (default: stdout)")
    args = parser.parse_args(argv)
    try:
        with open(args.inventory, encoding="utf-8") as source:
            report = assess(json.load(source))
        rendered = json.dumps(report, indent=2, allow_nan=False) + "\n"
        if args.output:
            with open(args.output, "w", encoding="utf-8") as destination:
                destination.write(rendered)
        else:
            print(rendered, end="")
    except (OSError, ValueError, OverflowError) as error:
        parser.exit(2, f"error: {error}\n")


if __name__ == "__main__":
    main()
