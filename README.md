# Reusable-IP-Signals
 I have a process that collects explicit or strongly evidenced requests discussed in my completed Teams meetings for a new demo, showcase, prototype, accelerator, technical capability, or reusable functionality. Notify Will privately through this automation's Teams result only when a credible new signal or new occurrence is found. 

## Data-center exit portfolio assessment

This customer-neutral prototype maps applications to infrastructure and application dependencies, compares hosting choices, and produces an indicative decision report. It requires Python 3 and uses only the standard library.

Run the synthetic example from the repository root:

```sh
python3 src/data_center_exit.py examples/data_center_inventory.json
python3 src/data_center_exit.py examples/data_center_inventory.json -o /tmp/exit-report.json
python3 -m unittest discover -s tests -p 'test_data_center_exit.py' -v
```

The CLI emits a JSON report to stdout by default, or to the specified output file. Invalid inventory or file errors produce an error on stderr and exit code 2.

### Inventory contract

Use the example as a template. The root object has `infrastructure` and `applications` arrays. Each infrastructure item has a unique nonempty `id`, a `location` (`on_prem`, `cloud`, or `colocation`), and non-negative finite numeric `vcpu`, `memory_gb`, and `storage_gb` capacity values. Represent each shared infrastructure asset only once.

Each application has a unique `id`, a `name`, and:

- `infrastructure`: a nonempty array of infrastructure IDs it uses.
- `dependencies`: an array of application IDs it depends on, directed from consumer to provider. Empty arrays are allowed; references must exist, be unique, and cannot point to the application itself.
- `lifecycle`: `active` or `retire`; `retire` means retirement has been proposed, not completed.
- Boolean `cloud_ready`, `modernize`, `on_prem_required`, and `colocation_ready`: assessed hosting readiness, modernization preference, a requirement to stay on premises, and suitability for colocation, respectively. `false` for `on_prem_required` should mean an owner has confirmed no such constraint. If unknown, use `true` to avoid recommending exit prematurely. Use `false` for unknown readiness.

Capture complete infrastructure and dependency inventories before relying on the output; an empty dependency list is an assertion that no dependencies are known, not proof that none exist. The tool rejects missing fields, duplicate IDs and references, dangling references, and invalid capacities rather than silently filling gaps.

### Decision rules and interpretation

For each application the report lists current infrastructure, the supplied decision evidence, a selected path, its reason, and eligibility and reasons for retirement, modernization, cloud migration, colocation migration, and retention. In precedence order:

1. A retirement candidate is assigned `retire`.
2. An active application with an on-premises constraint is assigned `retain`.
3. A cloud-ready application is assigned `modernize` if modernization is preferred, otherwise `migrate_cloud`.
4. An application not cloud-ready but suitable for colocation is assigned `migrate_colocation`.
5. Otherwise, it is assigned `retain` pending further assessment.

The `residual_on_prem` view sums the **full** capacity of each on-premises asset referenced by at least one retained application, once even when shared. Unassigned on-premises assets are listed separately in `unassigned_on_prem`: investigate them rather than assuming they can be removed. Existing cloud and colocation assets are excluded from the on-premises footprint. These figures assume the recommended changes are completed; they do not model transitional capacity, partial allocations, infrastructure utilization, costs, or future sizing.

The directed dependency view highlights different-path connections and active applications depending on retirement candidates. It is an input to, not a substitute for, validating connectivity, coupling, replacement and sequencing. The choices use declared metadata, not automatic discovery or a cost, risk, performance, regulatory, or feasibility analysis. Review them with owners before making commitments; actual residual capacity may be higher if migration or retirement is blocked.

### Demonstration decision report

With the included synthetic inventory, the report recommends modernizing Catalog, retaining Records, migrating Transfer to colocation, retiring Archive, and migrating Portal to cloud. The indicative residual is **48 vCPU, 192 GB memory, and 3,000 GB storage** across `shared-compute` and `legacy-host`. `unused-host` adds **4 vCPU, 16 GB memory, and 200 GB storage** of unassigned capacity requiring investigation.

Records depends on the proposed retirement candidate Archive; confirm a replacement or change the retirement decision before execution. Catalog and Transfer depend on retained Records, so assess cross-hosting connectivity and sequencing. Validate inventory completeness, readiness and constraints, compare actual destination cost and risk, resolve these dependencies, and then revise the plan and footprint with application owners.
