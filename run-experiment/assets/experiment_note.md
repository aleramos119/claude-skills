# exp_<ID> — <title>

- **Status:** planned  <!-- planned | approved | running | done | abandoned -->
- **Config:** `Experiments/Config/<module>/exp_<ID>_<name>.yaml`
- **Script:** `Code/<module>/run/<script>.py`
- **Results:** `Experiments/Results/<module>/exp_<ID>_<name>/`
- **Methods tested:** <M-<NNN>, ... (registry IDs)>
- **Serves:** Main Plan, phase <n> / Side Plan — <topic>

## Plan
<Written before the run, and never edited after it. Deviations go in Results.>

- **Hypothesis:** <what we expect and why>
- **Method and exact variant:** <registry IDs and the variant's parameters>
- **Parameters and initial conditions:** <the config's base block, summarised>
- **Sweep:** <what is varied, over which values>
- **Baseline / comparison:** <what the result is compared against>
- **Metrics and success criteria:** <what is measured, and what counts as success>
- **Uncertainty:** <stochastic: seeds, number of independent replicates, and the
  error estimate to report (standard error, or a CI of stated level).
  Deterministic: the controls that bound the numerical error (dt, tolerance,
  truncation) and how their effect is checked>
- **Cost estimate:** <runtime x runs, memory, local or cluster>
- **Approval:** <"approved by <who> on <date>", or "not required: no new method
  or methodology change">

## Results
<After the run. Numbers copied from summary.csv / the result files, never typed
from memory. Every stochastic number with its uncertainty and n. Negative and
inconclusive results included. Figures linked.>

- **Run:** <date, commit (from metadata.yaml), host, runtime, status>
- **Deviations from the plan:** <none, or what changed and why>

## Conclusions
<What the evidence supports, and how strongly. Whether the hypothesis held and
the success criteria were met. What it means for the method entries and the
plan.>
