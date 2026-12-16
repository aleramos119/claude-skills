---
name: run-experiment
description: "For researchers running numerical experiments in Python inside a project set up with new-research-project (one with Experiments/Config/, Code/common/experiment.py and Documentation/Experiments/). The procedure for every experiment there: assigning the exp_<ID>, writing the plan before the run, the config-driven YAML and run script, running locally or on SLURM, reporting uncertainty, and recording results in the experiment note, the experiment index and the method registry. Use it whenever you are about to design, create, modify, run, re-run, submit or sweep an experiment, benchmark, scan or parameter study, or record or interpret an experiment's results, even a quick re-run or 'just try it at n = 16'. The project's CLAUDE.md requires it. Not for projects without that layout, not for running the unit tests, and not for plotting results that are already recorded."
---

# Run an experiment

An experiment in this project is not done when the script finishes. It is done
when someone who was not there can find, from one `exp_<ID>`, what was planned,
what code ran with which parameters, what came out, how certain it is, and what
it means. This skill is the procedure that makes that true. Follow every step,
including for small re-runs: the run nobody wrote down is the one you cannot
reproduce six months later.

Rules here replace nothing in CLAUDE.md; they are the experiment part of it,
kept here so they are in front of you when they apply. Where CLAUDE.md requires
approval (a new method, a change in methodology), that still holds.

## Step 0 — Orient

- Confirm the project layout: `Experiments/Config/`, `Code/common/experiment.py`,
  `Documentation/Experiments/Experiment — Index.md`. If they are missing, this is
  not a project this skill applies to; say so.
- Read the main plan (`Documentation/Plans/Main Plan.md`): which phase or side
  plan does this experiment serve? If none, say so to the user: an experiment
  outside the plan may be fine, but it should be a choice.
- Find the methods involved in the method registry
  (`Documentation/Methods/Method — Index.md`). **A method with no entry, or a
  materially new variant, stops here**: CLAUDE.md section 2 requires the
  explanation and my approval before anything based on it is implemented or run.

## Step 1 — ID and name

```bash
python <skill-dir>/scripts/next_exp_id.py                      # next free ID
python <skill-dir>/scripts/next_exp_id.py --variant-of <name>  # for a variant
```

IDs are **globally unique across the whole `Experiments/Config/` tree**, never
per folder, never reused, never suffixed with a letter (no `exp_0006b`). Gaps
stay gaps. Per-folder numbering looks fine until two folders both start at
`exp_0001`; after that a result directory name no longer identifies an
experiment. The helper also warns about collisions already present.

- **New base experiment:** `exp_<ID>_<name>`, e.g. `exp_0007_preconditioning`.
- **Variant** (same base, one parameter changed):
  `exp_<ID>_<base name>_<subID>_<param change>`. `<ID>` is a fresh global ID;
  `<subID>` counts variants of that base (the base itself is `001`, so the first
  variant is `002`); `<param change>` is a short token. Example: the T = 4.0
  variant of `exp_0006_solver_comparison` is
  `exp_0008_solver_comparison_002_t4`.

Changing a parameter of an experiment that has already run makes a variant with
a new ID. Do not edit the old config and re-run it under the old ID: its note and
its results would then describe different things.

## Step 2 — The plan, before anything runs

Copy `assets/experiment_note.md` to
`Documentation/Experiments/exp_<ID> — <title>.md` and fill in the header and the
**Plan** section: hypothesis, method and exact variant (registry IDs),
parameters, sweep, baseline, metrics and success criteria, uncertainty (below),
cost estimate. Add a row to `Experiment — Index.md` with status `planned`.

Then show the user the plan, concisely. **Wait for approval** if the experiment
involves a new method, a change in methodology, or a deviation from the main
plan; record it in the note's Approval line. Otherwise record "not required" and
go on, but still show the plan: the user should never learn about an experiment
from its results.

The plan is never edited after the run starts. If the run has to deviate, the
deviation goes in the Results section, with the reason. A plan rewritten to match
the result is worse than no plan, because it looks like a prediction.

### Uncertainty, planned up front

Decide how the result's uncertainty will be known *before* running, because it
decides how many runs you need:

- **Stochastic results** (sampling, Monte Carlo, trajectories, random
  initialisation, noisy data): fix the seeds in the config, choose the number of
  independent replicates `n`, and say which error estimate will be reported:
  the standard error of the mean (std with `ddof=1`, divided by √n), or a
  confidence interval of stated level (for small `n`, from the t-distribution).
  Replicates are simplest as a sweep axis over the seed, so each replicate is
  one run with its own row in `summary.csv`:

  ```yaml
  sweep:
    mode: grid
    axes:
      - {parameter: data.dt, values: [0.1, 0.05]}
      - {parameter: seed, values: [1, 2, 3, 4, 5]}
  ```

- **Deterministic results**: state which controls bound the numerical error
  (step size, tolerance, truncation, basis size) and how their effect will be
  checked, e.g. by repeating at a tighter setting.

A single stochastic run is not a result. If cost forces `n = 1`, the plan says
so, and every number from it is labelled "single run, no error estimate".

## Step 3 — Config first, then code

**The config is the single source of truth.** Every constant the run uses
(sizes, step sizes, rates, sample counts, iteration counts, sweep ranges,
tolerances, seeds) is read from the YAML. Nothing is hardcoded in the script,
and the YAML is never a mere record of what the script happens to do. The config
plus the git commit must determine the numbers completely; a constant in the
source drifts from the config silently, and then the result directory no longer
says what produced it.

1. **Write the YAML** in `Experiments/Config/<module>/exp_<ID>_<name>.yaml`.
   Set `experiment: exp_<ID>` and `name: <name>`: the framework derives the
   result directory `<output_dir>/exp_<ID>_<name>/` from them. The schema
   (`description`, `script`, `output_dir`, optional `slurm`, `base`, `sweep`) is
   documented at the top of `Code/common/experiment.py`. Two YAML traps:
   - write positive exponents with a sign, `1.0e+4`, never `1.0e4`: PyYAML reads
     the unsigned form as a *string*, which then fails deep inside numpy;
   - coerce numeric reads in the script, `float(params[...])`.
2. **Write or reuse the run script** in `Code/<module>/run/`. A variant normally
   reuses its base's script with `--config`. A new script:
   - defines `DEFAULT_CONFIG = REPO_ROOT / "Experiments/Config/.../exp_<ID>_<name>.yaml"`;
   - for a standard sweep, implements `run_one(params, out_dir) -> dict` and ends
     with `raise SystemExit(cli_main(DEFAULT_CONFIG, run_one))`;
   - for a benchmark that sweeps internally and writes its own CSV, uses
     `cfg, out_dir = load_benchmark_config(DEFAULT_CONFIG)`;
   - has no module-level `UPPERCASE = <number>`;
   - follows the pattern of `exp_0001_example.py`, if it is still there.
3. **Run the guardrails**: `python -m pytest Code/tests/ -q`. They check, by
   parsing the source, that the script loads its config, bakes in no constants,
   and that every ID is `exp_<digits>` and globally unique. The pre-commit hook
   runs them too, so a violation will not commit anyway; finding it now is
   cheaper. (`plot_*.py`, `submit*.py` and `__init__.py` are exempt.)

## Step 4 — Run

Set the index row to `running`. Run from the repo root:

```bash
python Code/<module>/run/<script>.py                    # default config
python Code/<module>/run/<script>.py --config <path>    # another config
```

On the cluster: check the job first, then submit, then bring results home:

```bash
python Code/run/submit.py --config <path> --dry-run
python Code/run/submit.py --config <path>
Code/run/sync_results.sh --dry-run <subpath>     # check host_base() once per machine
```

A sweep becomes a job array of one task per run, plus a dependent job that
rebuilds `summary.csv` and `metadata.yaml`.

Do not change the method, parameters, objective, baseline or evaluation while the
experiment is in progress. If a change becomes necessary, stop, explain it, and
ask (CLAUDE.md section 2). The changed experiment is a variant with a new ID.

If the run fails or is stopped, the experiment is not done; record what happened
in the note before anything else.

## Step 5 — Record

Everything here comes from the files the run wrote: `summary.csv`,
`metadata.yaml`, `runs/<run_id>/`. Never type a number from memory or from what
the method "should" give, and never round in a way that changes a conclusion.

1. **The note's Results section**: the run line (date, the commit from
   `metadata.yaml`, host, runtime, status); the numbers; the deviations from the
   plan, or "none". Report every stochastic number as estimate ± uncertainty with
   `n` and the kind of estimate (e.g. "0.031 ± 0.004 (standard error, n = 5)").
   Negative and inconclusive results are results; write them as carefully as
   positive ones.
2. **The note's Conclusions**: what the evidence supports and how strongly,
   whether the hypothesis held, whether the success criteria were met. A
   difference smaller than its uncertainty is not a finding.
3. **The index row**: status `done` (or `abandoned`, with the reason) and a
   one-line outcome. An abandoned experiment keeps its row and its note: what
   did not work is as much a result as what did.
4. **The method registry**: add `exp_<ID>` to each tested method's
   `Experiments` field. An experiment does not by itself make a method `tested`:
   that status requires a verification test against an independent reference
   (CLAUDE.md section 3).
5. **The plans**: link the experiment from its main-plan phase or side plan,
   and note what it changes there. A change to the plan itself needs approval.
6. **Paper claims**: if a sentence in the paper rests on this experiment, update
   its row in `Presentation/Paper/Claims.md` (CLAUDE.md section 9).
7. **Commit** the config, script, note and index together, so the commit that
   records the result also contains what produced it.

## Step 6 — Report

Tell the user, briefly, in the shape of CLAUDE.md's end-of-task report: what was
planned and what actually ran, what changed from the plan, the results with their
uncertainties (negative ones included), what they support, and what remains
open. Link the note.

## Things that go wrong

**Running first, documenting after.** The plan written after the result always
agrees with it. Write it first, every time.

**Re-running under an old ID with a changed config.** The note, the index and
the result directory then describe different experiments. A changed parameter is
a variant.

**Quoting a single stochastic run as a number.** Without `n` and an error
estimate a difference between two runs means nothing. If there is only one run,
say so next to the number.

**Copying numbers by hand.** Read them from `summary.csv`. A transcribed number
that is wrong survives into the paper.

**Silently fixing the experiment mid-run.** A changed tolerance, baseline or
objective in the middle of a sweep produces a table where rows mean different
things. Stop, explain, ask, and make it a variant.
