#!/usr/bin/env python3
"""Generate and execute reviewed, requirement-linked JSON test cases."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys


def load_json(path):
    with open(path, encoding="utf-8") as source:
        return json.load(source)


def write_json(path, value):
    with open(path, "w", encoding="utf-8") as target:
        json.dump(value, target, indent=2, ensure_ascii=False, allow_nan=False)
        target.write("\n")


def nonempty(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def make_cases(requirements, proposals=None):
    if not isinstance(requirements, list) or not requirements:
        raise ValueError("requirements must be a non-empty list")
    by_id = {}
    cases = []
    seen_cases = set()

    def add_case(item, requirement_id):
        if not isinstance(item, dict):
            raise ValueError("each case must be an object")
        case_id = nonempty(item.get("id"), "case id")
        if case_id in seen_cases:
            raise ValueError(f"duplicate case id: {case_id}")
        if item.get("suite") not in ("functional", "regression"):
            raise ValueError(f"{case_id}: suite must be functional or regression")
        if "input" not in item or "expected" not in item:
            raise ValueError(f"{case_id}: input and expected are required")
        seen_cases.add(case_id)
        cases.append({
            "id": case_id, "requirement_id": requirement_id,
            "application": by_id[requirement_id]["application"],
            "suite": item["suite"], "input": item["input"],
            "expected": item["expected"],
        })

    for requirement in requirements:
        if not isinstance(requirement, dict):
            raise ValueError("each requirement must be an object")
        req_id = nonempty(requirement.get("id"), "requirement id")
        if req_id in by_id:
            raise ValueError(f"duplicate requirement id: {req_id}")
        nonempty(requirement.get("description"), f"{req_id} description")
        nonempty(requirement.get("application"), f"{req_id} application")
        examples = requirement.get("examples", [])
        if not isinstance(examples, list):
            raise ValueError(f"{req_id}: examples must be a list")
        by_id[req_id] = {
            "id": req_id, "description": requirement["description"],
            "application": requirement["application"],
        }
        for example in examples:
            add_case(example, req_id)

    if proposals is not None:
        if not isinstance(proposals, list):
            raise ValueError("proposals must be a list")
        for proposal in proposals:
            if not isinstance(proposal, dict):
                raise ValueError("each proposal must be an object")
            req_id = proposal.get("requirement_id")
            if not isinstance(req_id, str) or req_id not in by_id:
                raise ValueError(f"unknown proposal requirement: {req_id}")
            add_case(proposal, req_id)
    return {"requirements": list(by_id.values()), "cases": cases}


def prompt_for(requirements):
    # Validate the requirements before offering them to a model.
    make_cases(requirements)
    return (
        "Act as a test designer. Propose additional boundary, negative, and "
        "regression cases for the requirements below. Return ONLY a JSON array "
        "of objects with unique id, requirement_id, suite (functional or "
        "regression), input, and expected. Use the same JSON interface and "
        "output shape as the examples. Do not invent requirements or change "
        "application behavior. A human must review every expected value before "
        "execution. Do not include sensitive data.\n\n"
        + json.dumps(requirements, indent=2, ensure_ascii=False, allow_nan=False)
        + "\n"
    )


def run_case(case, applications, directory, timeout):
    result = {key: case[key] for key in
              ("id", "requirement_id", "application", "suite", "input", "expected")}
    command = applications.get(case["application"])
    if command is None:
        return {**result, "status": "error", "detail": "Application is not configured",
                "remediation": "Configure the application adapter and rerun."}
    try:
        completed = subprocess.run(
            command, input=json.dumps(case["input"], allow_nan=False),
            capture_output=True, text=True, cwd=directory, timeout=timeout, check=False,
        )
        if completed.returncode:
            return {**result, "status": "error",
                    "detail": f"Adapter exited with code {completed.returncode}",
                    "remediation": "Inspect the adapter and application logs, then rerun."}
        actual = json.loads(completed.stdout, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        return {**result, "status": "error", "detail": str(error),
                "remediation": "Check adapter availability, timeout, and JSON output, then rerun."}
    equal = (json.dumps(actual, sort_keys=True, allow_nan=False) ==
             json.dumps(case["expected"], sort_keys=True, allow_nan=False))
    return {**result, "actual": actual, "status": "passed" if equal else "failed",
            "remediation": None if equal else
            "Compare actual behavior with the requirement and reviewed oracle; fix the defect or update the approved expectation."}


def execute(pack, config, directory, workers=4, timeout=5):
    if not isinstance(pack, dict) or not isinstance(pack.get("requirements"), list) or not isinstance(pack.get("cases"), list):
        raise ValueError("case pack must contain requirements and cases lists")
    # Revalidate a case pack, including traceability and duplicate identifiers.
    validated = make_cases(pack["requirements"], pack["cases"])
    for supplied, case in zip(pack["cases"], validated["cases"]):
        if supplied.get("application") != case["application"]:
            raise ValueError(f"{case['id']}: application does not match requirement")
    if not isinstance(config, dict) or not isinstance(config.get("applications"), dict):
        raise ValueError("config must contain an applications object")
    applications = config["applications"]
    for name, command in applications.items():
        nonempty(name, "application id")
        if not isinstance(command, list) or not command or any(not isinstance(arg, str) or not arg for arg in command):
            raise ValueError(f"{name}: command must be a non-empty array of strings")
    if workers < 1 or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("workers and timeout must be positive")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda case: run_case(case, applications, directory, timeout), validated["cases"]))
    coverage = []
    for requirement in validated["requirements"]:
        linked = [result for result in results if result["requirement_id"] == requirement["id"]]
        coverage.append({**requirement, "case_count": len(linked),
                         "passed": sum(result["status"] == "passed" for result in linked),
                         "status": "uncovered" if not linked else
                         "passed" if all(result["status"] == "passed" for result in linked) else "attention",
                         "remediation": "Add reviewed cases for this requirement." if not linked else None})
    counts = {status: sum(result["status"] == status for result in results)
              for status in ("passed", "failed", "error")}
    digest = hashlib.sha256(json.dumps(validated, sort_keys=True, ensure_ascii=False,
                                       allow_nan=False).encode("utf-8")).hexdigest()
    return {"execution": {"timestamp_utc": datetime.now(timezone.utc).isoformat(),
                          "case_pack_sha256": digest, "applications": applications,
                          "workers": workers, "timeout_seconds": timeout},
            "summary": {"requirements": len(coverage),
                        "requirements_with_cases": sum(item["case_count"] > 0 for item in coverage),
                        "requirements_passing": sum(item["status"] == "passed" for item in coverage),
                        "cases": len(results), **counts},
            "coverage": coverage, "results": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prompt = sub.add_parser("prompt", help="print a prompt for an external AI assistant")
    prompt.add_argument("requirements")
    generate = sub.add_parser("generate", help="generate a case pack from reviewed examples and proposals")
    generate.add_argument("requirements")
    generate.add_argument("--proposals")
    generate.add_argument("--output", required=True)
    run = sub.add_parser("run", help="execute a case pack and write an audit report")
    run.add_argument("cases")
    run.add_argument("--config", required=True)
    run.add_argument("--output", required=True)
    run.add_argument("--workers", type=int, default=4)
    run.add_argument("--timeout", type=float, default=5)
    args = parser.parse_args(argv)
    try:
        if args.action == "prompt":
            print(prompt_for(load_json(args.requirements)), end="")
        elif args.action == "generate":
            write_json(args.output, make_cases(load_json(args.requirements),
                                              load_json(args.proposals) if args.proposals else None))
        else:
            report = execute(load_json(args.cases), load_json(args.config),
                             Path(args.config).resolve().parent, args.workers, args.timeout)
            write_json(args.output, report)
            print(json.dumps(report["summary"], indent=2))
            if (report["summary"]["failed"] or report["summary"]["error"] or
                    report["summary"]["requirements_with_cases"] != report["summary"]["requirements"]):
                return 1
    except (OSError, ValueError, TypeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
