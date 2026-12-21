# Reusable-IP-Signals
 I have a process that collects explicit or strongly evidenced requests discussed in my completed Teams meetings for a new demo, showcase, prototype, accelerator, technical capability, or reusable functionality. Notify Will privately through this automation's Teams result only when a credible new signal or new occurrence is found. 

## AI model resilience evaluation accelerator

This offline Python prototype evaluates a synthetic support-triage agent across
model substitutions and simulated outages. It uses only invented examples and
two deterministic local model stand-ins; it does not call or measure a real
model or gateway.

### Run locally

Python 3.9 or later is required; there are no external dependencies. From the
repository root:

```sh
python3 -B resilience.py
python3 -B resilience.py --scenario outage-fallback
python3 -B -m unittest discover -s tests -v
```

The default run emits one JSON line per case and scenario, followed by a
summary. Each case records the policy, ordered alias/model attempts, selected
model, actual and expected outcomes, and evaluation results. The supplied data
produces 15 checks with zero failures. Exit status is 0 for success, 1 for
evaluation or exhausted-route failures, and 2 for invalid input or configuration.

### Architecture and configuration

`dataset.json` contains labeled inputs and expected category/action pairs. The
agent stand-ins classify each input and return a structured outcome. The gateway
resolves a policy's ordered aliases through `config.json` to model identifiers,
then calls the first available model. Only unavailability triggers the next
route; a wrong answer is an evaluation failure, not a reason to silently retry.
Attempts and decisions are reported for every case.

The supplied scenarios demonstrate:

| Scenario | Policy and expected decision |
| --- | --- |
| `normal` | `standard` selects `primary` / `model-original`. |
| `substitution` | `substituted` selects `replacement` / `model-replacement`. |
| `outage-fallback` | `standard` sees `model-original` unavailable and selects `backup` / `model-backup`. |

Each outcome must exactly match its case's expected category and action; when
multiple scenarios run, it must also match the first successful outcome for
that case. An exhausted route fails the check. The dataset, aliases, policy
order, model-to-adapter mapping, and scenario outage lists are configurable.
Aliases in a policy must resolve to distinct models. Supply alternate JSON
files using `--config PATH` and `--dataset PATH`, or select a scenario with
`--scenario NAME`. Scenario names must not be `all`, which selects every
configured scenario.

### Extending

Add synthetic cases with unique IDs, input text, and expected category/action
pairs, then run all scenarios to compare model paths. For new outcome types,
update the agent's category/action contract and validation in `resilience.py`.
To integrate a real gateway, replace or extend the local adapter dispatch while
preserving the structured outcome and explicit `ModelUnavailable` contract.
Add adapter-specific tests and handle provider timeouts, authentication,
privacy, safe logging, and retry budgets at that boundary. Simulated outages
are configuration flags, not actual network fault injection; these checks are a
starting point, not proof of production model equivalence or availability.
