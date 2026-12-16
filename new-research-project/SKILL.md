---
name: new-research-project
description: "Scaffolds a new computational research project for researchers who run numerical experiments in Python (simulation, numerical methods, optimisation, machine learning, data analysis), keep notes in Obsidian, write papers in LaTeX and use graphify; optionally run on a SLURM cluster. Interviews the user for the location and the research question, then creates the folder structure (Code/, Experiments/, Documentation/, Presentation/), a config-driven experiment framework with guardrail tests, a tailored CLAUDE.md, a git repository and graphify integration. Use it whenever the user wants to start, set up or scaffold a new research project, paper project or simulation study, even if they only say 'I'm starting a new project on X' or 'set up a repo for my next study'. Not for an existing project, non-research software, research whose code is not Python, or non-computational (wet-lab, field, purely theoretical) work."
---

# New research project

Create a research project that is ready to work in: a predictable folder
structure, an experiment framework that enforces reproducibility, a CLAUDE.md
written for this project's actual subject, a git repository, and a graphify
knowledge graph wired in.

## The one rule about ordering

**Ask first, create nothing until both answers are in.** The user asked for this
explicitly, and it matters beyond politeness: the research question determines
the module names, the CLAUDE.md vocabulary, and the first method-registry entry.
A tree created before you know the subject has to be renamed afterwards, and
renaming a module after `git init` means the first commit records a name nobody
chose.

So: no `mkdir`, no file writes, no `git init` before Step 1 is complete.

## Step 1 — Interview

Two questions. Ask them together if the interface allows it, so the user answers
once rather than waiting through a round trip.

**Where it goes.** Projects are organised as
`<projects-root>/<area>/<project_name>/`, with `snake_case` for area and name.
People keep their research in different places, so do not assume a root. If the
user named a path, use it. Otherwise ask where they keep research projects; once
you have a root, offer its existing research areas as options, read live:

```bash
ls -d <projects-root>/*/ 2>/dev/null
```

Present those as choices plus "a new area", and ask for the project name
separately. Confirm the full resolved path back to the user as part of the next
step rather than asking again.

**Who it is for.** The framework is Python, the documentation is an Obsidian vault and the paper is LaTeX. If the
answer below shows the project's code will not be Python, or the work is not computational, say so before
scaffolding: the experiment framework and guardrails would not apply, and the user may prefer not to use this skill.

**What it is about.** Free-form, and the more the user writes the better the
CLAUDE.md gets. What you need out of it:

- the subject and the question the project exists to answer;
- the vocabulary — the systems, methods, objects and symbols it will talk about;
- what the code will be organised around, which becomes the module names under
  `Code/` and `Experiments/Config/` (e.g. `data_pipeline`, `model_fitting`);
- anything already decided: a starting method, a known baseline, a paper being
  written towards.

If the answer is a single line ("some optimisation stuff"), ask one follow-up
before scaffolding rather than inventing the rest. You are about to write a
CLAUDE.md that every future session in this project will follow; guessing its
contents is the one failure that costs more than a round trip.

Propose module names back to the user and let them correct you. They must be
lowercase Python identifiers, because they become importable packages. If the
project has no obvious decomposition yet, one module is right — do not invent a
structure to look thorough. `core` is the fallback.

## Step 2 — Scaffold

```bash
python <skill-dir>/scripts/scaffold.py \
  --target <projects-root>/<area>/<project_name> \
  --title "<Human Readable Title>" \
  --module <module_1> [--module <module_2> ...] \
  --remote-project "<area>/<project_name>" \
  [--author "<name>"] [--affiliation "<institute>"]
```

The LaTeX title pages take the author from `git config user.name` unless
`--author` is given; pass `--affiliation` only if the user mentioned one.

It refuses to touch a non-empty directory, so a typo costs nothing. Opt out of
parts with `--no-slurm`, `--no-documentation`, `--no-presentation`, `--no-mcp`,
`--no-git`.

What it creates, and why each piece earns its place:

- `Code/common/experiment.py` — the config-driven sweep framework. A run script
  gets sweeps, result directories, `summary.csv`, peak-memory sampling and full
  provenance (git commit, host, CPU, package versions, SLURM environment) for the
  cost of one `run_one(params, out_dir) -> dict` callback.
- `Code/tests/test_experiments_config_driven.py` and
  `Code/tests/test_method_registry.py` — the guardrails that make the rules real.
  The first parses every run script and fails if constants are baked in or
  experiment IDs collide; the second fails if a method is marked `tested`
  without naming an existing verification test. A pre-commit hook (tracked in
  `Code/run/git-hooks/`, installed by `Code/run/install_hooks.sh`, which the
  scaffold runs after `git init`) runs both on every commit. Rules nothing
  checks are rules that decay.
- `Code/analysis/{style,io}.py` — publication plotting (serif + LaTeX, 600 dpi)
  and result-directory lookup.
- `Code/<module>/run/exp_0001_example.py` + its config — a runnable example
  (step-size convergence of explicit Euler). It makes the framework legible as
  working code and gives the test suite something to check. Tell the user it is
  scaffolding to be replaced.
- `Experiments/{Config,Results,Provenance}/` — configs tracked, results
  gitignored except for the `.gitkeep` skeleton, so a clone keeps the shape
  without the bulk.
- `Documentation/{Plans,Methods,Experiments,Bibliography,Templates}/` — the
  Obsidian vault. `Templates/` holds the note formats CLAUDE.md points at, so
  CLAUDE.md can stay short.
- `Presentation/{Paper,Slides}/`, with `Paper/Claims.md` linking every paper
  claim to its evidence.
- `Code/run/submit.py` + `sync_results.sh`, `.mcp.json`, `.gitignore`,
  `<name>.code-workspace`.

Then verify, because a scaffold that does not run is worse than none:

```bash
cd <target> && python -m pytest Code/tests/ -q && python Code/<module_1>/run/exp_0001_example.py
```

Both must pass before you go on. If the example fails, fix it rather than
reporting success with a caveat.

## Step 3 — Write the prose documents

`README.md`, `CLAUDE.md`, `Documentation/Plans/Main Plan.md`,
`Documentation/Methods/Method — Index.md`, and
`Documentation/Experiments/Experiment — Index.md` with the note for the example
experiment, and `Documentation/Bibliography/Bibliography — Index.md`, in that
order. These are the tailored part and the reason the
interview happened.

**Read `references/documents.md` before writing them.** It specifies what each
file must contain, which parts of the CLAUDE.md are copied verbatim from
`assets/templates/claude_md_protocol.md` and which you write from the interview,
how to write the main plan without inventing a research programme, how to seed
the method registry without inventing method names the user never proposed,
how to record the example experiment in the experiment index, and why the
bibliography starts empty.

The short version: `README.md` documents the tree that now exists (and only what
exists); `CLAUDE.md` is a project-specific head followed by the shared protocol
verbatim and ends by pointing at the main plan; the main plan states the
question, what the user decided, and every choice they did not make, written as
an open question; the method registry gets its structure and, if the user named
a starting method, one real entry; the experiment index gets one row for
`exp_0001`, and its note records the numbers from the run you made in Step 2;
the bibliography index gets its structure and, at most, the works the user named
as `to read`. No literature review at setup: a review written from memory
instead of a search is a list of citations nobody can trust.

## Step 4 — Wire up graphify

Do not hand-write graphify instructions into CLAUDE.md. graphify ships the
canonical versions and updates them when its own commands change:

```bash
cd <target>
graphify claude install    # appends the `## graphify` section + search/read hooks
graphify hook install      # post-commit auto-rebuild of the graph
```

`graphify claude install` appends to `CLAUDE.md`, so run it **after** Step 3 or
it lands in the middle of the file. It also writes `.claude/settings.json`;
`.claude/` is gitignored, so those hooks stay on this machine, which is what you
want for per-user tooling.

Then build the initial graph:

```bash
graphify .                 # code + prose; prose needs an LLM API key
graphify . --code-only     # fallback: if the above stops with "no LLM API key found"
```

Semantic extraction of the prose documents (CLAUDE.md, the plans, the indexes)
needs an LLM API key in the environment (Gemini, Anthropic or OpenAI). Without
one, `graphify .` stops before building anything; use `--code-only`, which
needs no key and builds the graph from the code alone. Tell the user the prose
is not in the graph and that `graphify . --update` adds it once a key is set.

On a fresh scaffold this takes a moment and produces little, because there is
almost no code yet — say so plainly rather than presenting a near-empty graph as
a deliverable. Its value starts at the first real commit, and the post-commit
hook keeps it current from then on.

## Step 5 — First commit

```bash
cd <target>
git add -A
git commit -m "Scaffold <project title>

Folder structure, config-driven experiment framework, CLAUDE.md with the
research protocol, and graphify integration."
```

Check what is staged before committing. `.gitignore` should be keeping
`.mcp.json`, `.claude/`, `graphify-out/` and `Experiments/Results/**` out — if
any of those appear in `git status`, stop and fix the ignore rules rather than
committing them. `.mcp.json` is the one that matters: it is the file that
normally holds credentials.

The guardrail pre-commit hook runs on this first commit. If it refuses, fix
what it reports; never commit with `--no-verify` to get past it, because the
first commit is the one that shows the rules hold.

Local only. Do not create a GitHub remote or push unless the user asks.

## Step 6 — Report

Tell the user, briefly:

- the path, and that the test suite and the example experiment both ran;
- the module names, so they can correct them while renaming is still cheap;
- what is deliberately a placeholder: the example experiment, the LaTeX
  skeletons, `host_base()` in `sync_results.sh` (a guess at the cluster path,
  must be edited before first use), and the Obsidian REST API key;
- that `.mcp.json` reads credentials from `GITHUB_PERSONAL_ACCESS_TOKEN` and
  `OBSIDIAN_API_KEY`, which need exporting in their shell profile;
- that experiments in this project go through the `run-experiment` skill, which
  CLAUDE.md requires: if it is not installed where they use Claude, it needs
  installing before the first real experiment;
- whether the graph was built with `--code-only`, and if so, that the prose
  documents are not in it yet;
- the first thing to do next, which is usually replacing `exp_0001_example` with
  the project's first real experiment.

Do not list every file. The README documents the tree; a second copy in chat is
noise.

## Things that go wrong

**Inventing the subject matter.** The most expensive failure mode. A CLAUDE.md
that confidently states conventions the user never chose will be obeyed by every
future session. When in doubt, leave it out and say you left it out.

**Copying from an existing project.** Tempting when the user already has a
project with a detailed, good CLAUDE.md. But its detail is about *its* subject.
Copy the protocol template (which is subject-neutral by construction) and write
the head fresh.

**Reporting success without running anything.** Run the test suite and the
example. The framework is copied code in a new tree; the first thing to verify is
that it actually imports there.

**Documenting what does not exist.** If the user passed `--no-presentation`, the
README must not have a `Presentation/` entry and CLAUDE.md must not point at
`main.tex`. Write the tree from what is on disk, not from this document.
