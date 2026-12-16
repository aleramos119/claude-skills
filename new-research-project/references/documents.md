# Writing the prose documents

`scaffold.py` builds everything mechanical. These documents carry the project's
own vocabulary and direction, so they are written from the interview answers,
not copied. Write them in this order — `README.md` describes the tree,
`CLAUDE.md` points at `README.md` and the main plan, the main plan carries the
research direction, the method registry is seeded from it, and the experiment
index records the one experiment that already exists. The bibliography index
comes last and starts nearly empty, because nothing has been read yet.

| File | Section below |
|---|---|
| `README.md` | 1 |
| `CLAUDE.md` | 2 |
| `Documentation/Plans/Main Plan.md` | 3 |
| `Documentation/Methods/Method — Index.md` | 4 |
| `Documentation/Experiments/Experiment — Index.md` + the `exp_0001` note | 5 |
| `Documentation/Bibliography/Bibliography — Index.md` | 6 |

---

## 1. README.md

`CLAUDE.md`'s first rule is "always read README.md at the start of a session", so
this file is doing real work every session, not decoration. It has to answer, for
someone who has never seen the project: what is this, where does code live, how
do I run an experiment, where do results land.

Required sections:

### Title and one paragraph
The human-readable title, then two or three sentences: what the project computes
and what question it exists to answer. Point at the paper draft
(`Presentation/Paper/main.tex`) and the method registry for the mathematical
background. State the install line (`pip install -r Code/requirements.txt`).

### Folder structure
An ASCII tree in a fenced block, with a trailing comment on every entry saying
what it is for. This is the section Claude reads to orient itself, so a bare tree
with no comments wastes the session that reads it. Mark executable scripts
distinctly (e.g. with `▶`) and close with the rule that makes
the tree predictable:

> **One rule for Code/: if it lives in a `run/` folder, you can execute it.
> Everything else is a library — import it, don't run it.**

Describe only what the scaffold actually created. An entry for a file that does
not exist is worse than no entry, because the next session will go looking.

### Running experiments
The concrete invocation, from the repo root, with the example experiment as the
worked case:

```bash
python Code/<module>/run/exp_0001_example.py                 # default config
python Code/<module>/run/exp_0001_example.py --config <path>  # another config
python -m pytest Code/tests/                                  # the guardrails
Code/run/install_hooks.sh                                     # after a fresh clone
```

Note that run scripts are always called from the repo root, that results land
in `Experiments/Results/<module>/<experiment>_<name>/` with `config.yaml`,
`metadata.yaml`, `summary.csv` and `runs/<run_id>/`, that a new experiment goes
through the `run-experiment` skill, and that the pre-commit hook runs the
guardrail tests on every commit. Also list `Documentation/Templates/` and
`Presentation/Paper/Claims.md` in the tree, with what they are for.

### Experiment framework
A short description of the config schema (`experiment`, `name`, `description`,
`script`, `output_dir`, optional `slurm`, `base`, `sweep`) and of what
`run_one(params, out_dir) -> dict` is expected to do. The full documentation is
the module docstring of `Code/common/experiment.py` — point at it rather than
duplicating it, because a duplicate goes stale.

### Cluster runs
Only if SLURM was scaffolded. Mention that `Code/run/sync_results.sh` has a
guessed `host_base()` that must be edited before first use, and show the
`--dry-run` check.

---

## 2. CLAUDE.md

Structure: a project-specific head, then the shared protocol verbatim, then the
graphify section that `graphify claude install` appends.

### The head (write this; it is the whole point of tailoring)

```markdown
# Project Configuration

<One paragraph: what this project studies, the physical system or mathematical
object, and the question it is trying to answer. Taken from the interview answer,
in the project's own vocabulary.>
```

Then, where the interview gives you the material for them, add project-specific
rules. Only add a rule you can state concretely — a vague rule is noise that
costs context every session. Candidates worth writing when they apply:

- **Vocabulary and notation.** The symbols the project uses and what they mean,
  so equations in chat and in files agree. Especially valuable where a symbol is
  overloaded in the literature.
- **The physical/mathematical setting.** What is being modelled and under which
  assumptions. This is what stops a plausible-sounding but wrong suggestion.
- **Known dependencies whose numerics matter.** If an engine or solver is
  installed editable, say so and point at `_EDITABLE_DEPENDENCIES` in
  `Code/common/experiment.py`.
- **Anything the user said must never happen.** State it as a rule with its
  reason, not as a bare prohibition.

Do not invent conventions the user did not state. An invented rule reads exactly
like a real one to the next session, and it will be followed.

Close the head with one line pointing at the main plan, e.g. "The research
question, what is decided and what is still open are in
`Documentation/Plans/Main Plan.md`." Keep the open decisions *there*, not in
CLAUDE.md: CLAUDE.md holds rules, which rarely change, and the plan holds the
state of the work, which changes all the time. A list of open questions copied
into CLAUDE.md goes stale the day the first one is answered.

### The shared protocol (copy verbatim)

Append `assets/templates/claude_md_protocol.md` unchanged. It carries the README
rule, the rule that every experiment goes through the `run-experiment` skill,
the pre-commit guardrails, the equation formatting rules, and the nine-part
research protocol (terminology, explain before implementing, method registry and
verification, experiments, communication, end-of-task report, plans, literature,
paper claims). It is deliberately short: the experiment rules live in the
`run-experiment` skill and the note formats in `Documentation/Templates/`, so
that every session does not pay for them up front.

Two things to adjust after copying, and only these:
- If `--no-documentation` was passed, the pointer to `Documentation/Templates/`
  and sections 3 (method registry), 7 (plans) and 8 (literature) point at files
  that do not exist; either drop them or repoint them at files that do. The
  `run-experiment` skill also expects `Documentation/Experiments/`; tell the user.
- If `--no-presentation` was passed, the equation-formatting section's reference
  to `Presentation/Paper/main.tex`, section 8's reference to
  `Presentation/Paper/references.bib` and section 9 (paper claims) need
  repointing or dropping.

### The graphify section (do not hand-write)

`graphify claude install` appends it. Hand-writing it means it goes stale the
next time graphify changes its own commands.

---

## 3. Documentation/Plans/Main Plan.md

The direction of the project, required by protocol section 7. Write it from the
interview, right after CLAUDE.md. It is the most tempting file to pad out,
because an empty phase list looks unfinished, and the most damaging to pad out,
because every later session will execute it.

```markdown
# Main Plan — <project title>

## Research question
<The question the project exists to answer, in the user's words as far as
possible.>

## Decided
<Only what the user actually stated: the system, the modules, a starting method,
a baseline, the paper being written towards. Each with the date (setup date).>

## Open decisions
<Everything the question depends on that the user did not decide: algorithm
choices, models, parameters, error metrics, libraries, what counts as success.
Phrase each as a question. This is the list that stops the next session from
quietly deciding them.>

## Phases
<Only if the user described a sequence of work. Otherwise:
"Not planned yet: to be drafted for approval once the open decisions above are
settled.">

## Side plans
None yet. Each detour gets `Side Plan — <topic>.md` in this folder and a line
here with its status (`open`, `closed`, `abandoned`).

## Change log
- <setup date>: plan created at project setup.
```

The Open decisions list matters more than any other section. When the user
gives a goal but no method, the setup is exactly the moment the unmade choices
are visible; a few sessions later they will have been made by default, in code,
without anyone deciding. Writing them down as questions keeps them in the user's
hands.

Do not create side plans at setup. They exist for detours, and there has been no
work yet to detour from.

---

## 4. Documentation/Methods/Method — Index.md

The registry that protocol section 3 requires. It is referenced from session one,
so it must exist from session one — an empty project with a dangling registry
reference teaches the next session that the rule is decorative.

Seed it with the structure and one worked entry showing the format:

```markdown
# Method — Index

Every method, algorithm and experimental variant used in this project, with a
stable ID. Statuses: `established` (from the literature), `proposed` (written
down, not approved), `approved` (approved to implement), `implemented` (code
exists), `tested` (verified against an independent reference by the test named
in its Verification field). Entry format: `Documentation/Templates/Method.md`.

⚠️ IDs are stable and never reused. Never silently redefine an entry.

---

## M-001 — <name of the first method, from the research direction>

- **Status:** proposed
- **Definition:** <the mathematical statement, or TODO with what is missing>
- **Motivation:** <the problem it addresses>
- **Assumptions:** <what must hold>
- **Differs from:** <the nearest established method, and how>
- **Source:** <bibliography key, or "new in this project">
- **Implementation:** <files, or "none yet">
- **Verification:** none yet
- **Experiments:** <exp IDs, or "none yet">
- **Limitations and open questions:** <what is unresolved>
```

The fields are those of `Documentation/Templates/Method.md`; keep them in step.
`Code/tests/test_method_registry.py` parses this file, so keep the
`## M-<NNN> — <name>` headings and the `- **Status:**` lines exactly in that
shape.

If the interview named a starting method or approach, make it `M-001` with
status `proposed` and fill in what the user actually said, marking the rest
`TODO`. If it named nothing specific, write the header and the status legend and
leave the first entry as a commented-out template — an invented `M-001` is worse
than an empty registry, because protocol section 1 forbids presenting invented
names as established.

Longer write-ups of a single method go as their own notes beside the index in
`Documentation/Methods/`, linked from the entry. Do not create any at setup:
there is nothing to write up yet.

---

## 5. Documentation/Experiments/Experiment — Index.md

The index the `run-experiment` skill maintains, with one row per experiment,
keyed by the same `exp_<ID>` as the config. At setup you create it; from then on
the skill adds rows. The scaffold already contains one
experiment, `exp_0001_example`, and the test step in SKILL.md has run it. So the
index starts with that row, and that experiment gets its note. An index that
leaves out an experiment which exists teaches the next session that the index is
optional.

```markdown
# Experiment — Index

Every experiment in this project, keyed by the `exp_<ID>` of its config in
`Experiments/Config/`. Statuses: `planned` (plan written, not approved),
`approved`, `running`, `done`, `abandoned` (kept, with the reason).
Each experiment has a note in this folder: `exp_<ID> — <title>.md`.

| ID | Title | Status | Methods | Config | Results | Outcome |
|---|---|---|---|---|---|---|
| exp_0001 | Example: Euler step-size convergence | done | none (scaffolding) | `Experiments/Config/<module>/exp_0001_example.yaml` | `Experiments/Results/<module>/exp_0001_example/` | Scaffolding only; error halves with dt as expected. Replace with the first real experiment. |
```

And the note, `Documentation/Experiments/exp_0001 — Example.md`. Real
experiment notes follow the `run-experiment` skill's template; this one is
scaffolding, so keep it short and honest about what it is:

```markdown
# exp_0001 — Example: Euler step-size convergence

**Status:** done · **Config:** `Experiments/Config/<module>/exp_0001_example.yaml`

## Plan
Scaffolding, not research. It exists so the experiment framework and its
guardrail tests have something to run on day one. Integrates dy/dt = -k y with
explicit Euler over a sweep of step sizes and compares against the exact
solution.

## Results
<the max_abs_error column of summary.csv, one line per dt, copied from the run
made during setup>

## Conclusions
The error is first order in dt, as expected for explicit Euler, so the
framework runs end to end. Delete this experiment, its config and its index row
once the first real experiment exists.
```

Fill the Results section from the `summary.csv` that the setup run actually
wrote. Never type numbers in from what Euler "should" give: the point of the
note is that it records the run that happened.

Do not create planned rows for experiments the user has not proposed. An
experiment comes into existence through the `run-experiment` skill, plan first,
and that has not happened yet for anything but the example.

---

## 6. Documentation/Bibliography/Bibliography — Index.md

The index that protocol section 8 requires. At setup it holds the structure and,
at most, the works the user named in the interview. Nothing else.

```markdown
# Bibliography — Index

Every work read or cited in this project. Keys match
`Presentation/Paper/references.bib`. Statuses: `to read`, `read`, `summarised`;
add `unverified` to any row whose details have not been checked against the work
itself.

| Key | Authors | Year | Title | Status | Why it matters here | Notes |
|---|---|---|---|---|---|---|

## Reviews and comparisons
- None yet. State-of-the-art reviews go in `State of the Art — <topic>.md`,
  comparisons in `Comparison — <A> vs <B>.md`.

## Coverage
Not searched yet.
```

**Do not write a state-of-the-art review at setup**, and do not fill the index
from memory. It is tempting, because the user has just described the field and
a review would look like progress. But a review written without searching is a
list of half-remembered papers whose authors, years and results cannot be
trusted, and protocol section 8 forbids exactly that. A review is research
work: it gets its own task, with real searches, once the user asks for it.

If the user named specific papers, authors or codes in the interview, add them
as `to read` rows with only what the user said. Leave out any field you would
have to supply from memory (year, full title, key), marking the row
`unverified` instead.
