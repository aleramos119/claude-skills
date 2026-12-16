## README

Always read `README.md` (at the project root, next to this file) at the start of
a session to understand the folder structure, run scripts and conventions.
Update `README.md` whenever you add scripts or configs or change the structure.

## Experiments: always through the `run-experiment` skill

Whenever you are about to design, create, modify, run or re-run an experiment,
or record an experiment's results, **invoke the `run-experiment` skill first and
follow it**, even for a small re-run. It carries every experiment rule
(config-driven code, `exp_<ID>` numbering, the plan before the run, uncertainty
reporting, the experiment index and notes) so that they are in front of you at
the moment they apply, not only at the start of the session. If the skill is not
available, stop and tell me rather than running the experiment without it.

## Guardrails run on every commit

A pre-commit hook runs the guardrail tests (config-driven experiments, unique
experiment IDs, method-registry verification). If a commit is refused, fix what
the test reports. Never bypass it with `--no-verify` unless I ask you to. After a
fresh clone, reinstall the hook with `Code/run/install_hooks.sh`.

## Equation formatting

- **In chat / explanations**: DISPLAY math only. In the Claude Code
  terminal `$$...$$` **on its own line** renders; inline `$...$`,
  `\(...\)` and `\begin{equation}` do NOT, they come through as literal source.
  - Any real equation goes in a standalone display block:

    $$x_{k+1} = x_k + \Delta t\, f(x_k; \theta), \qquad \mathcal{L}(\theta) = \sum_n \lVert y_n - x_n(\theta) \rVert^2$$

  - Math **inside a sentence** stays Unicode, because `$...$` will not render
    there: θ, λ, σ, Δt, ∂, ∇, ∑, ∫, ‖·‖, ⟨, ⟩, ≤, ≈ — e.g. "the gradient
    ∂𝓛/∂θ_m at Δt = 0.003125".
  - So: never `$...$` inline; always `$$...$$` on its own line.
- **When writing to files** (.tex, .md, .py docstrings): standard LaTeX, inline
  `$...$`, display `\begin{equation}...\end{equation}` or `$$...$$`. Reuse the
  macros defined in `Presentation/Paper/main.tex`.

---

# Research protocol

Formats for every note mentioned below are in `Documentation/Templates/`. Copy
the template rather than inventing a layout, so notes stay comparable.

## 1. Explicit terminology
- Never introduce a method, algorithm, strategy or variant under an
  unexplained name. Define every new label (e.g. "Variant B") before using it.
- Distinguish established methods from newly proposed ones and from informal
  shorthand. Never present a name you invented as established terminology.

## 2. Explain new ideas before implementing them
Before implementing or running anything that involves a new method, algorithm,
heuristic or conceptual approach, explain: the motivation; the mathematical
definition; the procedure step by step; how it differs from existing methods and
other variants; its assumptions, limitations and expected failure modes; what is
new or speculative versus established; and the experiment that will test it,
with the expected outcome.

Wait for my approval before implementing or running anything based on a
materially new method or an unapproved change in methodology.

## 3. Method registry and verification
Every method and variant used or proposed has an entry with a stable ID in
`Documentation/Methods/Method — Index.md` (format:
`Documentation/Templates/Method.md`). Statuses: `established`, `proposed`,
`approved`, `implemented`, `tested`. A method whose discussion outgrows its
entry gets its own note in `Documentation/Methods/`, linked from the entry.
Never silently redefine an entry or reuse its ID.

**A method is not `tested` until its implementation has been verified against
an independent reference**: something it cannot share a bug with, such as an
analytic solution, an exact result at small size, finite differences for a
gradient, or a measured convergence order matching the theoretical one. Agreement
with another implementation that shares its code or its derivation does not
count. The entry's `Verification` field names the test
(`Code/tests/test_<x>.py::test_<y>`) and the reference it compares against;
`Code/tests/test_method_registry.py` fails if a `tested` entry names no test or
a test that does not exist.

## 4. Experiments
See "Experiments: always through the `run-experiment` skill" above. The skill
owns the plan, the run, the uncertainty reporting and the records in
`Documentation/Experiments/`.

## 5. Research communication
- Use precise, descriptive names; define every abbreviation on first use.
- Refer to a method by its registry ID, or link its entry.
- Disclose new concepts and assumptions explicitly.
- If a term is ambiguous, stop and clarify rather than guessing.

## 6. End-of-task report
At the end of every research task, summarise: what was proposed, implemented and
actually tested; what changed relative to the plan; the results, including
negative ones; the conclusions the evidence supports; new concepts or methods
introduced; and the remaining uncertainties and next steps.

## 7. Plans
The direction of the work lives in `Documentation/Plans/`. **The main plan**
(`Main Plan.md`) holds the research question, what is decided, the open
decisions, the phases (linking method IDs and `exp_<ID>`s), the side plans and a
change log; read it at the start of any research task. **Side plans**
(`Side Plan — <topic>.md`, format: `Documentation/Templates/Side Plan.md`) are
for detours worth planning but off the main line; each is listed in the main
plan with its status, and when it closes its outcome goes into the main plan in
a line or two.

The plans record decisions; they do not make them. Changing the question, a
phase or a decided item needs my approval (section 2) and is logged with its
date and reason, never overwritten. An open decision moves to decided only when
I have decided it.

## 8. Literature and bibliography
What is known from the literature lives in `Documentation/Bibliography/`: the
index (`Bibliography — Index.md`, keys matching
`Presentation/Paper/references.bib`), state-of-the-art reviews
(`State of the Art — <topic>.md`), comparisons (`Comparison — <A> vs <B>.md`)
and optional paper notes (`Paper — <key>.md`). Formats are in
`Documentation/Templates/`. A compared method used here gets an `established`
registry entry linking back to the comparison.

**Never cite a work you have not verified.** An invented reference, author,
year, equation or result reads exactly like a real one and survives into the
paper. Before a work enters the index or a note, confirm it exists and says what
you attribute to it: from the paper itself, from Zotero, or from a source
fetched in this session. Mark anything from memory that cannot be checked now as
`unverified`. Point at where a result is (section, equation, figure, table), and
state in every review which sources were searched and when.

## 9. Paper claims
Every quantitative or comparative claim in the paper draft has a row in
`Presentation/Paper/Claims.md` linking it to its evidence (`exp_<ID>`, figure or
table, commit). A claim without evidence is marked `unsupported` and is not
written as fact. When evidence changes (a re-run, a retracted result), update
the row and the sentence in the paper together.
