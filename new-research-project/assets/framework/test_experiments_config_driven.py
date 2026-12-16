"""Guardrail: every experiment run script must be fully config-driven.

The failure mode this prevents: a run script that hardcodes its constants and
treats the experiment YAML as a mere provenance record -- the "does not load
this file at runtime" anti-pattern. When that happens the config and the run
drift apart silently, and a result directory no longer tells you what was run.

Two static rules, checked by parsing the source (nothing is executed — several
of these scripts run a benchmark or import heavy libraries at module load, so importing
them here is not an option):

  1. **It loads its config.** The script references a config loader —
     ``cli_main`` (the sweep framework) or ``load_benchmark_config`` (the
     internally-swept benchmarks) — and defines ``DEFAULT_CONFIG`` pointing at a
     YAML that exists on disk.

  2. **It bakes in no constants.** No module-level ``UPPERCASE = <number>`` (or
     list/tuple of numbers) assignment: every such value must come from the
     YAML. `DEFAULT_CONFIG` (a path) and the like are unaffected — this only
     flags numeric literals.

Scope: everything under ``Code/**/run/`` except ``__init__.py``, the
``plot_*.py`` scripts (they read result CSVs, not model constants), and
``submit.py`` and any other ``submit_*.py`` (the SLURM CLIs, not experiments).
"""

from __future__ import annotations

import ast
import pathlib
import re

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CODE = REPO_ROOT / "Code"
CONFIG_ROOT = REPO_ROOT / "Experiments" / "Config"

CONFIG_LOADERS = ("cli_main", "load_benchmark_config")


def _experiment_run_scripts() -> list[pathlib.Path]:
    """Every executable experiment script (excludes plots, submit, __init__)."""
    out = []
    for p in sorted(CODE.glob("**/run/*.py")):
        if p.name == "__init__.py" or p.name.startswith(("plot_", "submit")):
            continue
        out.append(p)
    return out


SCRIPTS = _experiment_run_scripts()
IDS = [str(p.relative_to(CODE)) for p in SCRIPTS]


def _is_numeric_literal(node: ast.AST) -> bool:
    """True for a number, a signed number, or a non-empty list/tuple of them."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        return _is_numeric_literal(node.operand)
    if isinstance(node, (ast.List, ast.Tuple)):
        return bool(node.elts) and all(_is_numeric_literal(e) for e in node.elts)
    return False


def _eval_path(node: ast.AST) -> pathlib.Path | None:
    """Resolve a ``REPO_ROOT / "a" / "b"`` expression to an absolute Path.

    Handles the two forms in use: ``REPO_ROOT / "dir" / "file.yaml"`` (``/``
    joins) and ``REPO_ROOT / "dir/file.yaml"`` (Python implicit string-literal
    concatenation collapses adjacent literals into one Constant). Returns None
    for anything else.
    """
    if isinstance(node, ast.Name) and node.id == "REPO_ROOT":
        return REPO_ROOT
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return pathlib.Path(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left, right = _eval_path(node.left), _eval_path(node.right)
        if left is not None and right is not None:
            return left / right
    return None


def _default_config_path(tree: ast.Module) -> pathlib.Path | None:
    """Resolve the DEFAULT_CONFIG assignment to an absolute Path, or None."""
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "DEFAULT_CONFIG" for t in node.targets
        ):
            return _eval_path(node.value)
    return None


def test_there_are_experiment_scripts_to_check():
    """Sanity: the discovery glob is not silently empty."""
    assert SCRIPTS, "no experiment run scripts discovered under Code/**/run/"


@pytest.mark.parametrize("script", SCRIPTS, ids=IDS)
def test_script_loads_its_config(script: pathlib.Path):
    """Rule 1: references a config loader + DEFAULT_CONFIG points at a real YAML."""
    src = script.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(script))

    assert any(loader in src for loader in CONFIG_LOADERS), (
        f"{script.relative_to(CODE)} is not config-driven: it must call one of "
        f"{CONFIG_LOADERS} so its constants come from the YAML, not the source."
    )

    cfg = _default_config_path(tree)
    assert cfg is not None, (
        f"{script.relative_to(CODE)} defines no DEFAULT_CONFIG = REPO_ROOT / \"…\" "
        f"— every experiment script must name its canonical config YAML."
    )
    assert cfg.is_file(), (
        f"{script.relative_to(CODE)} points DEFAULT_CONFIG at '{cfg.relative_to(REPO_ROOT)}', "
        f"which does not exist. Create the config or fix the path."
    )


@pytest.mark.parametrize("script", SCRIPTS, ids=IDS)
def test_script_has_no_baked_constants(script: pathlib.Path):
    """Rule 2: no module-level UPPERCASE numeric constant — read it from the YAML."""
    tree = ast.parse(script.read_text(encoding="utf-8"), filename=str(script))
    baked = []
    for node in tree.body:                       # module scope only
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (isinstance(target, ast.Name) and target.id.isupper()
                        and _is_numeric_literal(node.value)):
                    baked.append(f"L{node.lineno}: {target.id}")
    assert not baked, (
        f"{script.relative_to(CODE)} bakes in numeric constants that must come "
        f"from the experiment YAML instead: {', '.join(baked)}. "
        f"Load them via load_benchmark_config / cli_main."
    )


def _experiment_id(config_path: pathlib.Path) -> str | None:
    """The value of the top-level ``experiment:`` field, read without a YAML dep."""
    m = re.search(r"^experiment:\s*(\S+)", config_path.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else None


def test_experiment_ids_are_unique_and_numeric():
    """Naming convention: every config's id is exp_<digits>, GLOBALLY unique.

    Catches a tempting mistake: a variant reusing an
    existing id with a letter suffix (e.g. ``exp_0006b``) instead of taking the
    next free number.

    Uniqueness is across the WHOLE Config/ tree, not per subfolder. Per-folder
    numbering looks fine until two folders have each independently started at
    exp_0001, and then a result directory name no longer identifies an
    experiment without also carrying its folder. Renumbering after the fact is
    painful, so the rule is global from the first config.
    """
    seen: dict[str, str] = {}   # id -> "folder/filename"
    problems: list[str] = []
    configs = sorted(CONFIG_ROOT.glob("**/exp_*.yaml"))
    assert configs, f"no experiment configs found under {CONFIG_ROOT}"

    for cfg in configs:
        rel = cfg.relative_to(REPO_ROOT)
        eid = _experiment_id(cfg)
        if eid is None:
            problems.append(f"{rel}: no top-level 'experiment:' field")
            continue
        if not re.fullmatch(r"exp_\d+", eid):
            problems.append(
                f"{rel}: id '{eid}' is not exp_<digits> — no letter suffixes; "
                f"take the next free number and encode variants as "
                f"exp_<newID>_<name>_<subID>_<change>"
            )
        where = f"{cfg.parent.relative_to(CONFIG_ROOT)}/{cfg.name}"
        if eid in seen:
            problems.append(
                f"{rel}: id '{eid}' already used by '{seen[eid]}' — ids must be "
                f"unique across the whole Config/ tree, not just within a folder"
            )
        else:
            seen[eid] = where

    assert not problems, "experiment-id convention violations:\n  " + "\n  ".join(problems)
