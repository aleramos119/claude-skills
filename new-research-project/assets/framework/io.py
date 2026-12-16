"""Small IO helpers shared by the plotting scripts (a library, not runnable).

Locate experiment result directories and read their summary.csv / per-run
convergence CSVs, so each plot script stays about plotting.
"""

from __future__ import annotations

import csv
import datetime
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_ROOT = REPO_ROOT / "Experiments" / "Results"


def resolve_exp(exp) -> Path:
    """Accept an experiment dir as an absolute path, repo-relative path, or a
    path under Experiments/Results, and return the resolved directory."""
    p = Path(exp)
    for cand in (p, REPO_ROOT / p, RESULTS_ROOT / p):
        if cand.is_dir():
            return cand.resolve()
    msg = f"experiment results dir not found: {exp}"
    raise FileNotFoundError(msg)


def run_dirs(exp_dir: Path) -> list[Path]:
    """Per-run directories under <exp>/runs, in a stable order."""
    runs = exp_dir / "runs"
    if not runs.is_dir():
        return []
    return sorted((d for d in runs.iterdir() if d.is_dir()), key=lambda d: d.name)


def pick_run(exp_dir: Path, run: str | None) -> Path:
    """Choose a run dir by name, or the only/first one if `run` is None."""
    dirs = run_dirs(exp_dir)
    if not dirs:
        msg = f"no runs/ under {exp_dir}"
        raise FileNotFoundError(msg)
    if run is None:
        return dirs[0]
    for d in dirs:
        if d.name == run:
            return d
    names = ", ".join(d.name for d in dirs)
    msg = f"run '{run}' not found in {exp_dir} (have: {names})"
    raise FileNotFoundError(msg)


def _maybe_float(x: str):
    try:
        return float(x)
    except (TypeError, ValueError):
        return x


def read_csv(path) -> dict[str, list]:
    """Read a CSV into {column: [values]}, converting numeric cells to float."""
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return {}
    cols = rows[0].keys()
    return {c: [_maybe_float(r.get(c)) for r in rows] for c in cols}


def plot_path(exp_dir: Path, name: str, out: str | None) -> Path:
    """Output path for a figure: `out` if given, else <exp>/plots/<name>.pdf."""
    if out is not None:
        return Path(out)
    return exp_dir / "plots" / f"{name}.pdf"


def _git_commit() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True,
            stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None


def rel_to_repo(p) -> str:
    """Path relative to the repo root when possible, else the path as-is."""
    try:
        return str(Path(p).resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(p)


def figure_provenance(exp_dir: Path, sources, run: str | None = None) -> dict:
    """Where a figure came from, for its embedded metadata and sidecar caption:
    experiment, run, source data file(s), git commit, and generation time."""
    if isinstance(sources, (str, Path)):
        sources = [sources]
    return {
        "experiment": exp_dir.name,
        "run": run,
        "sources": [rel_to_repo(s) for s in sources],
        "git_commit": _git_commit(),
        "generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
