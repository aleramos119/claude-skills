# Claude skills for computational research projects

Two [Claude Code](https://claude.com/claude-code) skills that work as a pair:

| Skill | What it does |
|---|---|
| [`new-research-project`](new-research-project/) | Interviews you for the project's location and research question, then scaffolds the project: folder structure, a config-driven experiment framework with guardrail tests, a pre-commit hook, an Obsidian documentation vault (plans, method registry, experiment index, bibliography, note templates), LaTeX paper and slides, a tailored `CLAUDE.md`, a git repository and [graphify](https://github.com/Graphify-Labs/graphify) integration. |
| [`run-experiment`](run-experiment/) | The procedure for every experiment in such a project: the next global `exp_<ID>`, the plan written before the run, config first and then code, running locally or on SLURM, uncertainty reporting, and recording results in the experiment note, the index and the method registry. The `CLAUDE.md` written by `new-research-project` requires it. |

## Who it is for

Researchers doing **computational** work in **Python**: simulation, numerical
methods, optimisation, machine learning, data analysis. The skills assume this
toolchain:

- **Python** for all experiment code (numpy, PyYAML, matplotlib, pytest);
- **git**, with a pre-commit hook that runs the guardrail tests (bash, so Linux,
  macOS or WSL on Windows);
- **graphify** for the project's knowledge graph (required);
- **Obsidian** for the documentation vault and **LaTeX** for paper and slides
  (on by default, each can be left out);
- optionally **SLURM** for cluster runs, and **Zotero** and the GitHub MCP
  server for the integrations in `.mcp.json`.

They are not a fit for research whose code is in another language (Julia,
MATLAB, R, C++), or for non-computational work (wet-lab, field studies, purely
theoretical projects).

## Install

Copy or symlink each skill folder into your Claude Code skills directory:

```bash
git clone https://github.com/aleramos119/claude-skills.git
mkdir -p ~/.claude/skills
ln -s "$PWD/claude-skills/new-research-project" ~/.claude/skills/new-research-project
ln -s "$PWD/claude-skills/run-experiment" ~/.claude/skills/run-experiment
```

Then start a project with `/new-research-project`, or just ask Claude to set up
a new research project.

## Requirements

- Python 3.10+ with `numpy`, `PyYAML`, `matplotlib` and `pytest`
- `git`
- [`graphify`](https://github.com/Graphify-Labs/graphify) (`uv tool install graphifyy`). Building the
  graph from prose needs an LLM API key; without one the skill falls back to
  `graphify . --code-only`.
- Optional: SLURM for cluster runs; Obsidian with the Local REST API plugin,
  Zotero and the GitHub MCP server for the integrations in `.mcp.json`.

## Layout

```
<skill>/
├── SKILL.md      instructions Claude follows
├── scripts/      deterministic helpers (scaffolding, next experiment ID)
├── assets/       files copied into projects (framework code, templates, hooks)
├── references/   longer guidance loaded when needed
└── evals/        test cases (prompt, expected outcome, graders)
```

The test cases follow the layout `claude plugin eval` reads.

## License

MIT, see [LICENSE](LICENSE).
