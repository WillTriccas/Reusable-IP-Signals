#!/usr/bin/env python3
"""Offline, deterministic model routing and evaluation showcase."""

import argparse
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ACTIONS = {"billing": "review_charge", "technical": "troubleshoot", "general": "provide_information"}
KEYWORDS = {"billing": {"charge", "refund"}, "technical": {"error", "broken"}}


class ModelUnavailable(Exception):
    """A model cannot accept requests."""


def synthetic_model(adapter, text):
    """Return a structured agent outcome using one of two local model stand-ins."""
    if adapter == "synthetic-v1":
        words = set(re.findall(r"[a-z]+", text.lower()))
        category = next((name for name, terms in KEYWORDS.items() if words & terms), "general")
    elif adapter == "synthetic-v2":
        words = re.findall(r"[a-z]+", text.lower())
        category = next((name for name, terms in KEYWORDS.items()
                         if any(word in terms for word in words)), "general")
    else:
        raise ValueError(f"Unknown adapter: {adapter}")
    return {"category": category, "action": ACTIONS[category]}


def validate(config, dataset):
    models = config.get("models")
    aliases = config.get("aliases")
    policies = config.get("policies")
    scenarios = config.get("scenarios")
    if not all(isinstance(item, dict) and item for item in (models, aliases, policies, scenarios)):
        raise ValueError("models, aliases, policies, and scenarios must be non-empty objects")
    if any(adapter not in ("synthetic-v1", "synthetic-v2") for adapter in models.values()):
        raise ValueError("models must use a supported synthetic adapter")
    if any(not isinstance(model, str) or model not in models for model in aliases.values()):
        raise ValueError("each alias must reference a configured model")
    for name, route in policies.items():
        if (not isinstance(route, list) or not route
                or any(not isinstance(alias, str) or alias not in aliases for alias in route)):
            raise ValueError(f"policy {name} must list configured aliases")
        if len({aliases[alias] for alias in route}) != len(route):
            raise ValueError(f"policy {name} must not route to the same model twice")
    for name, scenario in scenarios.items():
        if not isinstance(scenario, dict) or scenario.get("policy") not in policies:
            raise ValueError(f"scenario {name} must reference a configured policy")
        unavailable = scenario.get("unavailable", [])
        if (not isinstance(unavailable, list)
                or any(not isinstance(model, str) or model not in models for model in unavailable)):
            raise ValueError(f"scenario {name} must list configured unavailable models")
    if not isinstance(dataset, list) or not dataset:
        raise ValueError("dataset must be a non-empty list")
    ids = set()
    for case in dataset:
        if (not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]
                or not isinstance(case.get("input"), str) or not case["input"].strip()
                or not isinstance(case.get("expected"), dict)):
            raise ValueError("each case needs an id, input, and expected outcome")
        if case["id"] in ids:
            raise ValueError(f"duplicate case id: {case['id']}")
        ids.add(case["id"])
        expected = case["expected"]
        if (set(expected) != {"category", "action"}
                or expected["category"] not in ACTIONS
                or expected["action"] != ACTIONS[expected["category"]]):
            raise ValueError(f"invalid expected outcome for {case['id']}")


def route(config, policy, unavailable, text):
    attempts = []
    for alias in config["policies"][policy]:
        model = config["aliases"][alias]
        try:
            if model in unavailable:
                raise ModelUnavailable(model)
            outcome = synthetic_model(config["models"][model], text)
        except ModelUnavailable:
            attempts.append({"alias": alias, "model": model, "status": "unavailable"})
            continue
        attempts.append({"alias": alias, "model": model, "status": "selected"})
        return outcome, attempts
    return None, attempts


def evaluate(config, dataset, scenario_names):
    results = []
    reference = {}
    for name in scenario_names:
        scenario = config["scenarios"][name]
        for case in dataset:
            outcome, attempts = route(config, scenario["policy"], scenario.get("unavailable", []), case["input"])
            matches_expected = outcome == case["expected"]
            consistent = outcome is not None and (case["id"] not in reference or outcome == reference[case["id"]])
            if outcome is not None:
                reference.setdefault(case["id"], outcome)
            results.append({
                "scenario": name, "case": case["id"], "policy": scenario["policy"],
                "attempts": attempts, "outcome": outcome, "expected": case["expected"],
                "matches_expected": matches_expected, "consistent": consistent,
            })
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config.json")
    parser.add_argument("--dataset", type=Path, default=ROOT / "dataset.json")
    parser.add_argument("--scenario", default="all", help="scenario name or all (default)")
    args = parser.parse_args(argv)
    try:
        with args.config.open(encoding="utf-8") as file:
            config = json.load(file)
        with args.dataset.open(encoding="utf-8") as file:
            dataset = json.load(file)
        if not isinstance(config, dict):
            raise ValueError("config must be an object")
        validate(config, dataset)
        names = list(config["scenarios"]) if args.scenario == "all" else [args.scenario]
        if any(name not in config["scenarios"] for name in names):
            raise ValueError(f"unknown scenario: {args.scenario}")
        results = evaluate(config, dataset, names)
    except (OSError, ValueError, TypeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    for result in results:
        print(json.dumps(result, sort_keys=True))
    failures = sum(not (result["matches_expected"] and result["consistent"]) for result in results)
    print(json.dumps({"summary": {"checks": len(results), "failures": failures}}, sort_keys=True))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
