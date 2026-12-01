# Reusable-IP-Signals
 I have a process that collects explicit or strongly evidenced requests discussed in my completed Teams meetings for a new demo, showcase, prototype, accelerator, technical capability, or reusable functionality. Notify Will privately through this automation's Teams result only when a credible new signal or new occurrence is found. 

## Hybrid resilience validation sandbox

This customer-neutral accelerator simulates a whole service with cloud,
managed-platform, and on-premises components. It produces a JSON timeline and
correlated impact, detection, remediation, and recovery events. **It does not
connect to, monitor, load-test, or inject faults into real systems.** Results
are model predictions, not evidence of actual recovery or operational
readiness. Actual experiments require separately designed integrations,
authorization, monitoring, and independent safety controls.

### Run the demonstration

With Python 3.9 or later, from the repository root:

```sh
python3 -B -m resilience.simulator resilience/example.json
python3 -B -m unittest discover -s tests -p 'test_resilience.py' -v
```

The sample service has a cloud portal depending on a managed data service and
a simulated on-premises gateway. The gateway fails at tick 2; detection occurs
at tick 3 and simulated remediation restores service at tick 5. Ticks are
logical steps, not elapsed time. The report goes to standard output; redirect it
to a file outside the repository if a retained artifact is needed.

### Configure an experiment

Copy `resilience/example.json` and pass the copy as the CLI argument. Each
component has a unique `name`, a `kind` (`cloud`, `managed-platform`, or
`on-premises`), and an optional `depends_on` list. `service` names the root
component. Dependencies must exist and form an acyclic graph. A component's
health is the worst of its own health and its dependencies' health; all
components start healthy. This deliberately conservative model has no
redundancy, partial dependency, latency, or real telemetry semantics.

The `scenario` specifies one reachable, allowed `target`, `start`, `duration`,
and total `steps`, plus nonnegative `detection_delay` and `remediation_delay`.
`type: "fault"` makes the target unavailable; `type: "load"` also requires a
positive numeric `load`, expressed as a multiple of capacity. Load through
1.0 is healthy, above 1.0 is degraded, and above 1.5 is unavailable.
Detection is simulated after the configured delay only while service impact
persists. Remediation stops the simulated experiment after its delay; otherwise
the fault clears automatically at the duration limit. Each timeline entry
records health at the end of its tick, after any remediation. Events record
transitions within a tick, including same-tick impact and recovery. Null
outcome ticks mean that the corresponding event did not occur.

`safety.allowed_targets` is an explicit allowlist, and
`safety.max_fault_duration` limits duration. Load scenarios additionally require
`safety.max_load`. Hard limits cannot be raised by configuration: 50
components, 100 ticks, fault duration 20 ticks, and load 2.0. The start must
be after the healthy baseline tick and the timeline must include a tick after
the configured fault ends, even when remediation would occur earlier. Invalid
configurations exit nonzero without running. These boundaries apply only to
this simulation; they do not protect any external system.

### Deploy and roll back the sandbox

The Docker Compose template builds a single non-root, read-only simulator
container with no network, dropped capabilities, and resource limits. It
simulates all three hosting types; it does not provision cloud, managed, or
on-premises infrastructure. From the repository root:

```sh
docker compose -f resilience/compose.yaml build
docker compose -f resilience/compose.yaml run --rm resilience-simulator
docker compose -f resilience/compose.yaml down --remove-orphans
```

To run a different configuration, mount a reviewed JSON file read-only and
override the default argument, for example:

```sh
docker compose -f resilience/compose.yaml run --rm \
  -v /absolute/path/scenario.json:/config/scenario.json:ro \
  resilience-simulator /config/scenario.json
```

Rollback is to stop the run (Ctrl-C or `docker compose -f
resilience/compose.yaml down --remove-orphans`). The template has no persistent
volumes or external resources; remove its local image with `docker compose -f
resilience/compose.yaml down --rmi local` if desired. Delete any report files
you separately retained according to your own retention policy.
