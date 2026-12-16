#!/usr/bin/env python3
"""Create the folder skeleton for a new research project.

This is the deterministic half of the `new-research-project` skill: given a
target path, a project name and the module names, it builds the tree, copies
the experiment framework, writes the config files and runs `git init`.

It deliberately does NOT write CLAUDE.md, README.md or the method registry.
Those three carry the project's own vocabulary and research direction, so the
model writes them from the interview answers after this script has run. The
split keeps the mechanical part reproducible and the editorial part thoughtful.

Usage:
    python scripts/scaffold.py --target <projects-root>/<area>/<name> \
        --title "Human Readable Title" \
        --module data_pipeline --module model_fitting

Everything optional is on by default; pass --no-<thing> to leave it out.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys

ASSETS = pathlib.Path(__file__).resolve().parent.parent / "assets"


# --------------------------------------------------------------------------- #
# Templates written inline (short, project-shaped) rather than kept as assets   #
# --------------------------------------------------------------------------- #

EXAMPLE_RUN = '''"""exp_0001 — example sweep: step-size convergence of explicit Euler.

⚠️ THIS IS SCAFFOLDING. It exists so that `python -m pytest Code/tests/` passes
and `summary.csv` has something in it on day one, and so the config-driven
pattern is visible as working code rather than as a rule in CLAUDE.md. Replace
it with the project's first real experiment and delete this notice.

The pattern to copy:

  - every constant comes from the YAML (`Code/tests/test_experiments_config_driven.py`
    fails the build if a run script hardcodes one);
  - `DEFAULT_CONFIG` names the YAML, so the script is runnable with no arguments;
  - `run_one(params, out_dir) -> dict` does one cell of the sweep and returns its
    metrics; the framework handles the sweep, the result dirs and the provenance.

Run:
    python Code/{module}/run/exp_0001_example.py
"""

from __future__ import annotations

import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from common.experiment import REPO_ROOT, cli_main  # noqa: E402

DEFAULT_CONFIG = REPO_ROOT / "Experiments/Config/{module}/exp_0001_example.yaml"


def run_one(params: dict, out_dir: pathlib.Path) -> dict:
    """Integrate dy/dt = -k y with explicit Euler; score against the exact solution."""
    k = float(params["system"]["decay_rate"])
    y0 = float(params["system"]["y0"])
    t_final = float(params["data"]["t_final"])
    dt = float(params["data"]["dt"])

    n_steps = int(round(t_final / dt))
    t = np.arange(n_steps + 1) * dt
    y = np.empty(n_steps + 1)
    y[0] = y0
    for i in range(n_steps):
        y[i + 1] = y[i] * (1.0 - k * dt)

    exact = y0 * np.exp(-k * t)
    abs_err = np.abs(y - exact)

    np.savez(out_dir / "trajectory.npz", t=t, y=y, exact=exact)

    return {{
        "n_steps": n_steps,
        "final_value": float(y[-1]),
        "final_exact": float(exact[-1]),
        "max_abs_error": float(abs_err.max()),
        "final_abs_error": float(abs_err[-1]),
    }}


if __name__ == "__main__":
    raise SystemExit(cli_main(DEFAULT_CONFIG, run_one))
'''

EXAMPLE_CONFIG = '''# exp_0001 — example sweep (scaffolding; replace with the first real experiment).
#
# The config is the single source of truth for an experiment: the run script
# reads every constant from here, so this file plus the git commit fully
# determines what was computed.
#
# ⚠️ Write positive exponents with a sign (1.0e+4, never 1.0e4) — PyYAML parses
# the unsigned form as a *string*, which then fails deep inside numpy instead of
# at load time.

experiment: exp_0001
name: example
description: >
  Step-size convergence of explicit Euler on dy/dt = -k y. Scaffolding, kept
  only so the framework and its guardrail tests have a working example.
script: Code/{module}/run/exp_0001_example.py
output_dir: Experiments/Results/{module}/

slurm:                       # only read by Code/run/submit.py
  partition: cpu
  time: "00:10:00"
  cpus_per_task: 1
  mem: 2G
  array: true

base:                        # everything held fixed
  system:
    decay_rate: 1.5
    y0: 1.0
  data:
    t_final: 4.0
    dt: 0.1
  seed: 1

sweep:
  mode: grid                 # grid = cartesian product; zip = paired
  axes:
    - parameter: data.dt
      values: [0.2, 0.1, 0.05, 0.025, 0.0125]
'''

PAPER_TEX = r'''% Paper draft for {title}.
\documentclass[11pt,a4paper]{{article}}

\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{amsmath, amssymb, graphicx, booktabs, microtype}}
\usepackage[margin=1in]{{geometry}}
\usepackage[hidelinks]{{hyperref}}

\graphicspath{{{{figures/}}}}

\title{{{title}}}
\author{{{author}}}
\date{{\today}}

\begin{{document}}
\maketitle

\begin{{abstract}}
TODO: one paragraph. What problem, what method, what result.
\end{{abstract}}

\section{{Introduction}}
TODO

\section{{Method}}
TODO

\section{{Results}}
TODO

\section{{Discussion}}
TODO

\bibliographystyle{{unsrt}}
\bibliography{{references}}

\end{{document}}
'''

SLIDES_TEX = r'''% Slides for {title}.
\documentclass[aspectratio=169]{{beamer}}

\usepackage[T1]{{fontenc}}
\usepackage{{amsmath, amssymb, graphicx, booktabs}}

\usetheme{{default}}
\setbeamertemplate{{navigation symbols}}{{}}
\graphicspath{{{{figures/}}}}

\title{{{title}}}
\author{{{author}}}
{institute}\date{{\today}}

\begin{{document}}

\frame{{\titlepage}}

\begin{{frame}}{{The problem}}
  TODO
\end{{frame}}

\begin{{frame}}{{Method}}
  TODO
\end{{frame}}

\begin{{frame}}{{Results}}
  TODO
\end{{frame}}

\end{{document}}
'''

OBSIDIAN_REST_API = {
    "apiKey": "REPLACE_ME: copy from Obsidian > Settings > Local REST API",
    "enableInsecureServer": False,
    "port": 27124,
}

CONFTEST = '''"""Suite-wide guard: optionally cap the test process's address space.

⚠️ Why this exists. Numerical code can ask for absurd amounts of memory from a
small fixture -- a product of two structured operators whose exact rank is 4 can
request tens of GiB if a compression step is missed. Without a cap the whole
pytest process gets OOM-killed, which tells you nothing about which test was at
fault and takes the machine down with it. With a cap the same mistake becomes an
ordinary `MemoryError` inside the one offending test, reported with its
traceback.

The cap is OFF unless `TEST_MEMORY_LIMIT_GB` is set, because the right value is
machine-specific and a cap inherited blindly is worse than none: on a cluster
node `--mem` already bounds the job, and a cap that is too low breaks the whole
suite rather than one test.

    TEST_MEMORY_LIMIT_GB=9 python -m pytest Code/tests/     # cap at 9 GiB
    TEST_MEMORY_LIMIT_GB=0 python -m pytest Code/tests/     # explicitly off

⚠️ Budget for BLAS. OpenBLAS reserves address space per thread at load, roughly
128 MiB each, and defaults to one thread per core. On a many-core machine a flat
8 GiB can fail before any test runs ("Memory allocation still failed after 10
retries"), so size the cap as headroom + 0.125 GiB x threads, or pin
OPENBLAS_NUM_THREADS.
"""

from __future__ import annotations

import os


def pytest_configure(config) -> None:  # noqa: ANN001, ARG001
    raw = os.environ.get("TEST_MEMORY_LIMIT_GB")
    if raw is None:
        return
    try:
        gb = float(raw)
    except ValueError:
        return
    if gb <= 0:
        return
    try:
        import resource
    except ImportError:          # not POSIX
        return
    limit = int(gb * 1024**3)
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)
    if soft == resource.RLIM_INFINITY or soft > limit:
        resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
'''

CLAIMS_MD = '''# Claims — {title}

Every quantitative or comparative claim in the paper draft, with the evidence
behind it (CLAUDE.md, research protocol section 9). A claim with no row here, or
with status `unsupported`, is not written in the paper as fact.

Statuses: `supported`, `weak` (evidence exists but is thin: one seed, one size,
a narrow sweep), `unsupported`, `retracted` (kept, with the reason).

| # | Claim (as worded in the paper) | Where in the paper | Evidence (exp_<ID>, figure / table) | Commit | Status |
|---|---|---|---|---|---|
'''

REQUIREMENTS = '''# Floors, not pins. Add the project's real dependencies here, and record the
# ones whose numerics matter in `_TRACKED_PACKAGES` in Code/common/experiment.py
# so every run's metadata.yaml stamps their versions.
numpy>=1.24
scipy>=1.10
PyYAML>=6.0
matplotlib>=3.7
pytest>=7.4
'''


# --------------------------------------------------------------------------- #
# Helpers                                                                       #
# --------------------------------------------------------------------------- #

def die(msg: str) -> None:
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(2)


def write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def touch(path: pathlib.Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def valid_module(name: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        die(f"module name {name!r} must be a lowercase python identifier "
            "(letters, digits, underscores; no spaces or hyphens)")
    return name


# --------------------------------------------------------------------------- #
# Main                                                                          #
# --------------------------------------------------------------------------- #


def latex_escape(text: str) -> str:
    """Escape the LaTeX specials that turn up in names and affiliations."""
    for ch, rep in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"),
                    ("#", r"\#"), ("_", r"\_"), ("{", r"\{"), ("}", r"\}")):
        text = text.replace(ch, rep)
    return text


def default_author() -> str:
    """git config user.name, so nobody's name is baked into the skill."""
    try:
        name = subprocess.run(["git", "config", "user.name"], capture_output=True,
                              text=True, check=False).stdout.strip()
    except OSError:
        name = ""
    return name or "TODO: author"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", required=True,
                    help="full path of the new project directory")
    ap.add_argument("--title", required=True,
                    help='human-readable title, e.g. "Error Control for Stiff Integrators"')
    ap.add_argument("--module", action="append", default=[], metavar="NAME",
                    help="a code module (repeatable); defaults to one called 'core'")
    ap.add_argument("--remote-project", default="",
                    help="<area>/<name> as it will be on the cluster (for sync_results.sh)")
    ap.add_argument("--remote-host", default="cluster",
                    help="ssh host alias for the cluster (default: cluster)")
    ap.add_argument("--author", default=None,
                    help="author for the LaTeX title pages (default: git config user.name)")
    ap.add_argument("--affiliation", default="",
                    help="institute line for the slides (default: none)")
    ap.add_argument("--no-slurm", action="store_true", help="omit the SLURM submit scripts")
    ap.add_argument("--no-documentation", action="store_true", help="omit the Documentation/ folder (an Obsidian vault)")
    ap.add_argument("--no-presentation", action="store_true", help="omit Paper/ and Slides/")
    ap.add_argument("--no-mcp", action="store_true", help="omit the .mcp.json template")
    ap.add_argument("--no-git", action="store_true", help="skip git init")
    args = ap.parse_args()
    author = latex_escape(args.author or default_author())

    target = pathlib.Path(args.target).expanduser().resolve()
    modules = [valid_module(m) for m in (args.module or ["core"])]
    name = target.name

    if target.exists() and any(target.iterdir()):
        die(f"{target} already exists and is not empty -- refusing to scaffold over it")

    created: list[str] = []

    # ---- directory skeleton ------------------------------------------------ #
    dirs = ["Code/common", "Code/run", "Code/analysis", "Code/tests",
            "Experiments/Config", "Experiments/Results", "Experiments/Provenance"]
    for m in modules:
        dirs += [f"Code/{m}/run", f"Experiments/Config/{m}", f"Experiments/Results/{m}"]
    if not args.no_documentation:
        dirs += ["Documentation/.obsidian/plugins/obsidian-local-rest-api",
                 "Documentation/Plans", "Documentation/Methods",
                 "Documentation/Experiments", "Documentation/Bibliography"]
    if not args.no_presentation:
        dirs += ["Presentation/Paper/figures", "Presentation/Slides/figures"]
    for d in dirs:
        (target / d).mkdir(parents=True, exist_ok=True)

    # Results/ is gitignored except for its skeleton, so a fresh clone keeps the
    # folder shape without the bulky data.
    touch(target / "Experiments/Results/.gitkeep")
    touch(target / "Experiments/Provenance/.gitkeep")
    for m in modules:
        touch(target / f"Experiments/Results/{m}/.gitkeep")
        # Config/<module>/ starts empty for every module but the first, and git
        # does not track empty folders: without this a clone loses them.
        touch(target / f"Experiments/Config/{m}/.gitkeep")

    # ---- the experiment framework ------------------------------------------ #
    shutil.copy2(ASSETS / "framework/experiment.py", target / "Code/common/experiment.py")
    shutil.copy2(ASSETS / "framework/style.py", target / "Code/analysis/style.py")
    shutil.copy2(ASSETS / "framework/io.py", target / "Code/analysis/io.py")
    shutil.copy2(ASSETS / "framework/test_experiments_config_driven.py",
                 target / "Code/tests/test_experiments_config_driven.py")
    shutil.copy2(ASSETS / "framework/test_method_registry.py",
                 target / "Code/tests/test_method_registry.py")
    write(target / "Code/tests/conftest.py", CONFTEST)
    created += ["Code/common/experiment.py (config-driven sweep framework)",
                "Code/analysis/{style,io}.py (publication plotting helpers)",
                "Code/tests/test_experiments_config_driven.py (guardrail: config-driven, IDs)",
                "Code/tests/test_method_registry.py (guardrail: `tested` needs a verification test)"]

    # ---- git hooks: tracked copy + installer --------------------------------- #
    hooks_dir = target / "Code/run/git-hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ASSETS / "hooks/pre-commit", hooks_dir / "pre-commit")
    shutil.copy2(ASSETS / "hooks/install_hooks.sh", target / "Code/run/install_hooks.sh")
    (hooks_dir / "pre-commit").chmod(0o755)
    (target / "Code/run/install_hooks.sh").chmod(0o755)

    for pkg in ["Code/common", "Code/run", "Code/analysis"] + [f"Code/{m}" for m in modules]:
        touch(target / pkg / "__init__.py")
    for m in modules:
        touch(target / f"Code/{m}/run/__init__.py")

    # ---- a working example, so day one is runnable ------------------------- #
    first = modules[0]
    write(target / f"Code/{first}/run/exp_0001_example.py", EXAMPLE_RUN.format(module=first))
    write(target / f"Experiments/Config/{first}/exp_0001_example.yaml",
          EXAMPLE_CONFIG.format(module=first))
    created.append(f"Code/{first}/run/exp_0001_example.py + its config (runnable example)")

    # ---- SLURM ------------------------------------------------------------- #
    if not args.no_slurm:
        shutil.copy2(ASSETS / "slurm/submit.py", target / "Code/run/submit.py")
        sync = (ASSETS / "slurm/sync_results.sh").read_text(encoding="utf-8")
        remote_project = args.remote_project or name
        sync = (sync.replace("__REMOTE_PROJECT__", remote_project)
                    .replace("__REMOTE_HOST__", args.remote_host))
        sync_path = target / "Code/run/sync_results.sh"
        write(sync_path, sync)
        sync_path.chmod(0o755)
        created.append("Code/run/{submit.py,sync_results.sh} (SLURM; EDIT host_base before use)")

    # ---- git / editor / MCP ------------------------------------------------ #
    shutil.copy2(ASSETS / "templates/gitignore.template", target / ".gitignore")
    write(target / "Code/requirements.txt", REQUIREMENTS)
    write(target / f"{name}.code-workspace",
          json.dumps({"folders": [{"path": "."}], "settings": {}}, indent=2) + "\n")

    if not args.no_mcp:
        shutil.copy2(ASSETS / "templates/mcp.json.template", target / ".mcp.json")
        created.append(".mcp.json (gitignored; credentials read from env vars)")

    # ---- Documentation/ (an Obsidian vault) --------------------------------- #
    if not args.no_documentation:
        write(target / "Documentation/.obsidian/plugins/obsidian-local-rest-api/data.json",
              json.dumps(OBSIDIAN_REST_API, indent=2) + "\n")
        tdir = target / "Documentation/Templates"
        tdir.mkdir(parents=True, exist_ok=True)
        for t in sorted((ASSETS / "documentation_templates").glob("*.md")):
            shutil.copy2(t, tdir / t.name)
        created.append("Documentation/Templates/ (note formats the CLAUDE.md protocol points at)")
        created.append("Documentation/{Plans,Methods,Experiments,Bibliography}/ (Obsidian "
                       "vault; the model writes the main plan and the three indexes)")

    # ---- LaTeX ------------------------------------------------------------- #
    if not args.no_presentation:
        write(target / "Presentation/Paper/main.tex", PAPER_TEX.format(title=args.title, author=author))
        write(target / "Presentation/Paper/references.bib",
              "% Bibliography for this project. Export entries from Zotero.\n")
        write(target / "Presentation/Paper/Claims.md", CLAIMS_MD.format(title=args.title))
        write(target / "Presentation/Slides/slides.tex", SLIDES_TEX.format(title=args.title, author=author,
                                    institute=f"\\institute{{{latex_escape(args.affiliation)}}}\n" if args.affiliation else ""))
        touch(target / "Presentation/Paper/figures/.gitkeep")
        touch(target / "Presentation/Slides/figures/.gitkeep")
        created.append("Presentation/{Paper,Slides} (LaTeX scaffolding; Paper/Claims.md "
                       "links each claim to its evidence)")

    # ---- git init (no commit -- the prose documents come next) ------------- #
    if not args.no_git:
        r = subprocess.run(["git", "init", "-q", str(target)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            die(f"git init failed: {r.stderr.strip()}")
        r = subprocess.run(["sh", str(target / "Code/run/install_hooks.sh")],
                           cwd=target, capture_output=True, text=True)
        if r.returncode != 0:
            die(f"installing the pre-commit hook failed: {r.stderr.strip()}")
        created.append("git repository initialised with the guardrail pre-commit hook "
                       "(nothing committed yet)")

    print(f"scaffolded {target}")
    for c in created:
        print(f"  + {c}")
    print("\nstill to write (the model does this, tailored to the project):")
    print("  - CLAUDE.md")
    print("  - README.md  (its 'Folder structure' block is what CLAUDE.md points at)")
    if not args.no_documentation:
        print("  - Documentation/Plans/Main Plan.md")
        print("  - Documentation/Methods/Method — Index.md")
        print("  - Documentation/Experiments/Experiment — Index.md")
        print("  - Documentation/Bibliography/Bibliography — Index.md")
    print("\nthen: graphify claude install && graphify hook install && git commit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
