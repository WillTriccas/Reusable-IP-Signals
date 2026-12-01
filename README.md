# Reusable-IP-Signals
 I have a process that collects explicit or strongly evidenced requests discussed in my completed Teams meetings for a new demo, showcase, prototype, accelerator, technical capability, or reusable functionality. Notify Will privately through this automation's Teams result only when a credible new signal or new occurrence is found. 

## Agent pilot value accelerator

This dependency-free Python 3 CLI assesses aggregate pilot evidence and emits a
JSON report with ranked candidates, adoption and outcome measures, a cost/value
dashboard, control exceptions, and a scale, refine, or stop recommendation.
The example is synthetic and customer-neutral.

```sh
python3 pilot_accelerator.py examples/pilot.json
python3 -m unittest discover -s tests
```

Copy the example JSON and replace its numbers and task descriptions with
appropriately sanitized pilot data. All fields are required. Task names must be
unique. Rate each candidate from 1 to 5 on value, feasibility, recurrence and
risk (5 is highest); mark the tasks actually selected for the pilot. The score
is the weighted average of those ratings, except risk is inverted as `6 - risk`.
Weights are non-negative and must sum to more than zero.

Record aggregate counts for eligible and active participants, attempts and
successful attempts. Baseline and assisted hours must cover the same work and
include review and unsuccessful attempts. Quality rates are comparable fractions
from 0 to 1 using the same quality definition; success and adoption rates are
also fractions. Consumption is a measured quantity in a consistently chosen
unit, such as requests or tokens. The input values and monetary assumptions use
one consistent currency and pilot period.

The report calculates adoption as active/eligible and success as successful
attempts/attempts; a zero denominator is reported as `null`. Hours saved are
baseline minus assisted hours. Variable cost is consumption times cost per unit;
total cost adds fixed cost. Gross time value is hours saved times value per hour,
and net value subtracts total cost. These are estimates, not realized financial
savings; assumptions and thresholds are included in the report. Include all
relevant costs in the unit or fixed-cost assumptions.

Controls check selected tasks against the configured risk ceiling, allowed data
classes and human-review requirement, and compare observed consumption and total
cost with their ceilings. Each violation is recorded as an exception. These are
**assessment checks**, not runtime enforcement: apply access, spending, review
and data protections in the actual agent environment independently. Do not put
sensitive data or individual identities into the input or report.

Any control exception recommends **stop** pending remediation. Otherwise the
report recommends **refine** if no task is selected, evidence is insufficient,
adoption or success is unavailable or below its threshold, pilot quality is
below its threshold or baseline, or net value is not positive. It recommends
**scale** only when all checks pass. Use the exception codes and reasons to
remediate or repeat the pilot. The report includes suggested next steps, including
a staged rollout and ongoing monitoring for a scale result. This is a decision
aid for a human adoption plan, not authorization to deploy.
