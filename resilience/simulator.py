"""Deterministic, simulation-only hybrid service resilience experiments."""

import argparse
import json
import sys


MAX_COMPONENTS = 50
MAX_STEPS = 100
MAX_FAULT_DURATION = 20
MAX_LOAD = 2.0
KINDS = {"cloud", "managed-platform", "on-premises"}
SEVERITY = {"healthy": 0, "degraded": 1, "unavailable": 2}


def integer(value, name, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}")
    return value


def validate(config):
    if not isinstance(config, dict):
        raise ValueError("configuration must be an object")
    components = config.get("components")
    if not isinstance(components, list) or not 1 <= len(components) <= MAX_COMPONENTS:
        raise ValueError(f"components must contain 1 to {MAX_COMPONENTS} entries")
    graph = {}
    for component in components:
        if not isinstance(component, dict):
            raise ValueError("each component must be an object")
        name = component.get("name")
        if not isinstance(name, str) or not name.strip() or name in graph:
            raise ValueError("component names must be nonempty and unique")
        if component.get("kind") not in KINDS:
            raise ValueError(f"invalid kind for {name}")
        dependencies = component.get("depends_on", [])
        if (not isinstance(dependencies, list)
                or any(not isinstance(item, str) for item in dependencies)
                or len(set(dependencies)) != len(dependencies)):
            raise ValueError(f"invalid dependencies for {name}")
        graph[name] = dependencies
    for name, dependencies in graph.items():
        if any(dependency not in graph for dependency in dependencies):
            raise ValueError(f"unknown dependency for {name}")

    visited, visiting = set(), set()

    def visit(name):
        if name in visiting:
            raise ValueError("dependency graph must be acyclic")
        if name not in visited:
            visiting.add(name)
            for dependency in graph[name]:
                visit(dependency)
            visiting.remove(name)
            visited.add(name)

    for name in graph:
        visit(name)
    root = config.get("service")
    if not isinstance(root, str) or root not in graph:
        raise ValueError("service must name a component")
    reachable = set()

    def collect(name):
        if name not in reachable:
            reachable.add(name)
            for dependency in graph[name]:
                collect(dependency)

    collect(root)
    scenario = config.get("scenario")
    safety = config.get("safety")
    if not isinstance(scenario, dict) or not isinstance(safety, dict):
        raise ValueError("scenario and safety must be objects")
    allowed = safety.get("allowed_targets")
    if (not isinstance(allowed, list) or not allowed
            or any(not isinstance(name, str) or name not in graph for name in allowed)):
        raise ValueError("allowed_targets must list known components")
    target = scenario.get("target")
    if not isinstance(target, str) or target not in allowed or target not in reachable:
        raise ValueError("target must be allowed and reachable from the service")
    max_duration = integer(safety.get("max_fault_duration"), "max_fault_duration", 1, MAX_FAULT_DURATION)
    steps = integer(scenario.get("steps"), "steps", 2, MAX_STEPS)
    start = integer(scenario.get("start"), "start", 1, steps - 1)
    duration = integer(scenario.get("duration"), "duration", 1, max_duration)
    if start + duration >= steps:
        raise ValueError("steps must include a tick after the fault ends")
    integer(scenario.get("detection_delay"), "detection_delay", 0, MAX_STEPS)
    integer(scenario.get("remediation_delay"), "remediation_delay", 0, MAX_STEPS)
    kind = scenario.get("type")
    if kind not in ("fault", "load"):
        raise ValueError("scenario type must be fault or load")
    if kind == "load":
        limit = safety.get("max_load")
        load = scenario.get("load")
        if (type(limit) not in (int, float) or not 0 < limit <= MAX_LOAD
                or type(load) not in (int, float) or not 0 < load <= limit):
            raise ValueError(f"load and max_load must be positive and at most {MAX_LOAD}")
    return graph


def run(config):
    graph = validate(config)
    scenario = config["scenario"]
    start = scenario["start"]
    end = start + scenario["duration"]
    detected = None
    remediated = None
    recovered = None
    events = []
    timeline = []
    previous = "healthy"
    was_impacted = False
    active = False

    def event(tick, name, **details):
        events.append({"tick": tick, "event": name, **details})

    for tick in range(scenario["steps"]):
        if tick == start:
            active = True
            event(tick, "experiment_started", target=scenario["target"], type=scenario["type"])
        if active and tick == end:
            active = False
            event(tick, "fault_cleared", cause="duration_limit")

        def states():
            result = {}

            def health(name):
                if name not in result:
                    own = "healthy"
                    if active and name == scenario["target"]:
                        if scenario["type"] == "fault" or scenario["load"] > 1.5:
                            own = "unavailable"
                        elif scenario["load"] > 1:
                            own = "degraded"
                    result[name] = max([own] + [health(dep) for dep in graph[name]], key=SEVERITY.get)
                return result[name]

            for name in graph:
                health(name)
            return result

        component_health = states()
        service_health = component_health[config["service"]]
        impacted_this_tick = service_health != "healthy"
        if service_health != "healthy" and not was_impacted:
            was_impacted = True
            event(tick, "service_impacted", health=service_health)
        if (active and service_health != "healthy" and detected is None
                and tick >= start + scenario["detection_delay"]):
            detected = tick
            event(tick, "impact_detected", health=service_health)
        if active and detected is not None and tick >= detected + scenario["remediation_delay"]:
            remediated = tick
            event(tick, "remediation_applied", action="stop_simulated_experiment")
            active = False
            event(tick, "fault_cleared", cause="remediation")
            component_health = states()
            service_health = component_health[config["service"]]
        if (previous != "healthy" or impacted_this_tick) and service_health == "healthy":
            recovered = tick
            event(tick, "service_recovered")
        previous = service_health
        timeline.append({"tick": tick, "service_health": service_health, "components": component_health})

    return {
        "mode": "simulation",
        "service": config["service"],
        "scenario": scenario,
        "events": events,
        "timeline": timeline,
        "outcome": {
            "impacted": was_impacted,
            "detection_tick": detected,
            "remediation_tick": remediated,
            "recovery_tick": recovered,
            "final_health": timeline[-1]["service_health"],
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", help="path to a JSON simulation configuration")
    args = parser.parse_args(argv)
    try:
        with open(args.config, encoding="utf-8") as source:
            config = json.load(source)
        report = run(config)
    except (OSError, ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
