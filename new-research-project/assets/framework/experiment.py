"""Config-driven experiment framework.

A script is driven by a YAML config:

    experiment: exp_0002
    name: sample_size_scan
    description: How does the fit error scale with the number of samples?
    script: Code/model_fitting/run/exp_0007_baseline.py
    output_dir: Experiments/Results/model_fitting/   # abs or repo-relative

    slurm:                      # optional — only used by Code/run/submit.py
      partition: cpu
      time: "02:00:00"
      cpus_per_task: 8
      mem: 16G
      array: true               # one array task per sweep run
      max_concurrent: 10

    base:                       # everything held fixed
      system: {...}
      seed: 1

    sweep:                      # optional
      mode: grid                # grid = cartesian product; zip = paired
      axes:
        - {parameter: data.n_samples, values: [1000, 10000, 100000, 1000000]}

`run_experiment(config_path, run_one)` creates ``<output_dir>/<experiment>_<name>/``
and writes:

    config.yaml            exact copy of the config used
    metadata.yaml          provenance (dates, runtime, peak memory, git, host, versions, seeds, slurm)
    summary.yaml           one entry per run: swept values + metrics
    summary.csv            the same, flat — the payload of a scan
    runs/<run_id>/metrics.yaml   per-run metrics + runtime + peak memory (plus whatever run_one writes)

`run_one(params, run_dir) -> dict` is the script-specific callback: `params` is
the `base` block with the swept values substituted in.

Cluster use (see `submit.py`): a sweep of N runs maps onto a SLURM job array of
N tasks, each executing one run via ``--run-index $SLURM_ARRAY_TASK_ID``; a
dependent job then rebuilds the summary with ``--collect``.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import csv
import datetime
import functools
import math
import os
import pathlib
import platform
import socket
import subprocess
import sys
import threading
import time
import traceback
from itertools import product
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]

# ---- PROJECT SETTINGS -- edit these two for this project's dependencies ---- #
#
# Dependencies installed EDITABLE (`pip install -e`), whose version strings
# cannot be trusted: an editable checkout reports the same version across many
# commits, so provenance has to record the git commit instead. Mapped
# distribution name -> importable module. See `editable_dependency_commits`.
# Leave empty if nothing is installed editable.
#
#     _EDITABLE_DEPENDENCIES = {"my-engine": "my_engine"}
#
# Each editable dependency can additionally be pinned to an exact commit in
# `Experiments/Provenance/<dist>_pin.yaml`; `assert_engine_pin` then refuses to
# run against anything else. With no pin file it is a no-op, so a fresh project
# runs unpinned until you decide a dependency is numerically load-bearing.
_EDITABLE_DEPENDENCIES: dict[str, str] = {}

# Packages whose versions are stamped into every run's metadata.yaml. Add the
# ones whose numerics your results depend on -- a version bump in any of these
# is a plausible explanation for a number that moved.
_TRACKED_PACKAGES = ("numpy", "scipy", "PyYAML", "matplotlib")
# --------------------------------------------------------------------------- #

_SLURM_ENV_KEYS = (
    "SLURM_JOB_ID", "SLURM_ARRAY_JOB_ID", "SLURM_ARRAY_TASK_ID", "SLURMD_NODENAME",
    "SLURM_JOB_PARTITION", "SLURM_CPUS_PER_TASK", "SLURM_MEM_PER_NODE",
    "SLURM_JOB_ACCOUNT", "SLURM_SUBMIT_DIR",
    # which node(s) and how many CPUs were actually allocated (vs requested)
    "SLURM_JOB_NODELIST", "SLURM_JOB_NUM_NODES", "SLURM_CPUS_ON_NODE",
    "SLURM_JOB_CPUS_PER_NODE", "SLURM_MEM_PER_CPU", "SLURM_NTASKS",
    "SLURM_JOB_NAME", "SLURM_SUBMIT_HOST", "SLURM_JOB_QOS",
)


def cpu_info() -> dict:
    """Which CPUs this process may actually run on, and how many.

    ``affinity`` is the concrete CPU id list from the scheduler's affinity mask
    (Linux ``sched_getaffinity``) — under SLURM this is the cgroup-pinned subset,
    which is what the job really got, as opposed to ``SLURM_CPUS_PER_TASK``
    (what was *requested*) or ``total_cpus`` (the whole machine).

    ``blas_threads`` records the thread-limiting env vars, because numpy's BLAS
    will happily spawn one thread per *machine* core and oversubscribe a
    single-CPU allocation unless one of these is set.
    """
    info: dict = {"total_cpus": os.cpu_count()}
    try:                                   # Linux/macOS; absent on some platforms
        cpus = sorted(os.sched_getaffinity(0))
        info["affinity_count"] = len(cpus)
        info["affinity"] = _compact_ranges(cpus)
    except AttributeError:
        pass
    threads = {v: os.environ[v] for v in
               ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                "NUMEXPR_NUM_THREADS") if v in os.environ}
    if threads:
        info["blas_threads"] = threads
    return info


def _compact_ranges(nums) -> str:
    """[0,1,2,5,7,8] -> '0-2,5,7-8' (how taskset/SLURM print CPU lists)."""
    out, start, prev = [], None, None
    for n in list(nums) + [None]:
        if start is None:
            start = prev = n
        elif n is not None and n == prev + 1:
            prev = n
        else:
            out.append(f"{start}" if start == prev else f"{start}-{prev}")
            start = prev = n
    return ",".join(out)


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

def load_config(path) -> dict:
    """Load and lightly validate an experiment config."""
    path = Path(path)
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    for key in ("experiment", "name", "output_dir", "base"):
        if key not in cfg:
            msg = f"config {path} is missing required key '{key}'"
            raise ValueError(msg)
    cfg["_config_path"] = str(path)
    return cfg


def _set_by_path(node: dict, dotted: str, value) -> None:
    """Set `node['a']['b'] = value` for dotted == 'a.b' (creating dicts as needed)."""
    keys = dotted.split(".")
    for k in keys[:-1]:
        node = node.setdefault(k, {})
    node[keys[-1]] = value


def expand_sweep(cfg: dict) -> list[dict]:
    """Expand `sweep` into a list of runs: {run_id, axes, params}.

    `params` is a deep copy of `base` with the swept values substituted."""
    base = cfg["base"]
    sweep = cfg.get("sweep")
    if not sweep or not sweep.get("axes"):
        return [{"run_id": "run", "axes": {}, "params": copy.deepcopy(base)}]

    axes = sweep["axes"]
    mode = sweep.get("mode", "grid")
    names = [a["parameter"] for a in axes]
    values = [list(a["values"]) for a in axes]

    if mode == "grid":
        combos = list(product(*values))
    elif mode == "zip":
        lengths = {len(v) for v in values}
        if len(lengths) != 1:
            msg = f"sweep mode 'zip' requires equal-length axes, got {[len(v) for v in values]}"
            raise ValueError(msg)
        combos = list(zip(*values))
    else:
        msg = f"unknown sweep mode '{mode}' (expected 'grid' or 'zip')"
        raise ValueError(msg)

    runs = []
    for combo in combos:
        params = copy.deepcopy(base)
        axmap = {}
        for name, val in zip(names, combo):
            _set_by_path(params, name, val)
            axmap[name] = val
        run_id = "_".join(f"{n.split('.')[-1]}={v}" for n, v in axmap.items())
        runs.append({"run_id": run_id, "axes": axmap, "params": params})
    return runs


# --------------------------------------------------------------------------- #
# Provenance
# --------------------------------------------------------------------------- #

def _git_info() -> dict:
    def _run(*args):
        try:
            return subprocess.check_output(args, cwd=REPO_ROOT, text=True,
                                           stderr=subprocess.DEVNULL).strip()
        except Exception:
            return None

    status = _run("git", "status", "--porcelain")
    return {
        "commit": _run("git", "rev-parse", "HEAD"),
        "branch": _run("git", "rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": None if status is None else bool(status),
    }


def _package_versions() -> dict:
    from importlib.metadata import PackageNotFoundError, version

    out = {}
    for name in _TRACKED_PACKAGES:
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            out[name] = None
    return out


def editable_dependency_commits() -> dict:
    r"""Resolved git state of every EDITABLE dependency. Never a version string.

    ⚠️ **AN EDITABLE INSTALL'S VERSION STRING IS BAKED AT INSTALL TIME AND LIES.**
    `pip install -e` computes the version once. After that the checkout can move
    by hundreds of commits, or to another branch, and the reported version does
    not change. Two machines can then run very different code under the same
    version string, and nothing in the results says so: a result that does not
    reproduce elsewhere looks like a problem with the method rather than with
    the code.

    This resolves the imported module to its file, walks up to the enclosing git
    repository and records the real HEAD, the branch, and whether the tree is
    DIRTY -- because a dirty checkout makes the commit a lie too.
    """
    import subprocess  # noqa: PLC0415
    from importlib import import_module  # noqa: PLC0415

    out: dict = {}
    for dist, module in _EDITABLE_DEPENDENCIES.items():
        entry: dict = {"module": module}
        try:
            mod = import_module(module)
            src = pathlib.Path(mod.__file__).resolve().parent
            entry["path"] = str(src)

            def _git(*args: str, cwd: pathlib.Path = src) -> str | None:
                try:
                    res = subprocess.run(["git", "-C", str(cwd), *args],
                                         capture_output=True, text=True, check=False,
                                         timeout=20)
                except (OSError, subprocess.SubprocessError):
                    return None
                return res.stdout.strip() if res.returncode == 0 else None

            entry["commit"] = _git("rev-parse", "HEAD")
            entry["branch"] = _git("rev-parse", "--abbrev-ref", "HEAD")
            status = _git("status", "--porcelain")
            entry["dirty"] = bool(status) if status is not None else None
        except Exception as exc:  # noqa: BLE001 - provenance must never fail a run
            entry["error"] = f"{type(exc).__name__}: {exc}"
        out[dist] = entry
    return out


def _default_pin_file() -> pathlib.Path:
    """Where `assert_engine_pin` looks when no path is given.

    One editable dependency -> `Experiments/Provenance/<dist>_pin.yaml` (with
    `-` as `_`). None, or more than one, -> a path that does not exist, so the
    check stays a silent no-op and you pass `pin_file=` explicitly instead.
    """
    if len(_EDITABLE_DEPENDENCIES) != 1:
        return REPO_ROOT / "Experiments/Provenance/engine_pin.yaml"
    dist = next(iter(_EDITABLE_DEPENDENCIES))
    return REPO_ROOT / f"Experiments/Provenance/{dist.replace('-', '_')}_pin.yaml"


def assert_engine_pin(pin_file: pathlib.Path | None = None) -> dict:
    r"""Abort unless every editable dependency is at its pinned commit.

    ⚠️ **A warning here would be useless, so this RAISES.** A 400-cell sweep
    emits warnings nobody reads; by the time a number looks odd the engine that
    produced it is unknowable.

    Returns the resolved state so callers can record it. Silently returns `{}`
    when no pin file exists, so a checkout without one still runs.
    """
    path = pin_file or _default_pin_file()
    if not path.exists():
        return {}
    pinned = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    actual = editable_dependency_commits()

    problems: list[str] = []
    for dist, want in pinned.items():
        got = actual.get(dist) or {}
        if got.get("commit") is None:
            problems.append(f"{dist}: could not resolve a git commit at {got.get('path')}")
            continue
        if got["commit"] != want["commit"]:
            problems.append(
                f"{dist}: running {got['commit'][:12]} (branch {got.get('branch')}) "
                f"but pinned to {want['commit'][:12]}")
        if got.get("dirty") and not want.get("allow_dirty", False):
            problems.append(
                f"{dist}: checkout at {got.get('path')} is DIRTY, so its commit "
                f"does not describe the code that will run")
    if problems:
        msg = ("engine pin mismatch -- refusing to run.\n  "
               + "\n  ".join(problems)
               + f"\n\nPin file: {path}\nFix the checkout, or update the pin "
                 f"deliberately and re-run the differential battery.")
        raise SystemExit(msg)
    return actual


def slurm_env() -> dict | None:
    """SLURM job context, or None when not running under SLURM."""
    env = {k: os.environ[k] for k in _SLURM_ENV_KEYS if k in os.environ}
    return env or None


def provenance() -> dict:
    """Environment/provenance snapshot recorded with every experiment."""
    return {
        "git": _git_info(),
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "cpu": cpu_info(),
        "python": {"version": sys.version.split()[0], "executable": sys.executable},
        "packages": _package_versions(),
        # ⚠️ The real engine identity. `packages` above cannot supply it for
        # an editable install; see `editable_dependency_commits`.
        "editable_dependencies": editable_dependency_commits(),
        "slurm": slurm_env(),
    }


# --------------------------------------------------------------------------- #
# Peak memory
#
# We report resident memory, not tracemalloc: almost all memory here is numpy /
# arrays allocated in C, which tracemalloc does not see. Parallel work often
# runs in a ProcessPoolExecutor, so the peak must span the whole process
# *tree*, not just this process. Two sources, best first:
#
#   1. cgroup v2 `memory.peak` — the high-water mark of the task's entire
#      cgroup (main process + every worker). Exact, and the same number SLURM
#      enforces `mem:` against. Only trusted under SLURM, where the cgroup is
#      scoped to this one task; a shared login-session cgroup would conflate
#      unrelated processes.
#   2. Sampled process tree — sum the PSS (proportional set size, so pages
#      shared across the tree are counted once) of this process and all its
#      descendants, tracked over the run. Works anywhere with /proc.
#
# The own-process RSS high-water mark (ru_maxrss) is folded in as a floor, so a
# single-process run reports its own reproducible RSS peak regardless of what
# else shares its libraries. All Linux; None where unavailable.
# --------------------------------------------------------------------------- #

_PAGE_SIZE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096


def _statm_rss_bytes(pid) -> int | None:
    """Resident set size of `pid` in bytes from /proc/<pid>/statm."""
    try:
        with open(f"/proc/{pid}/statm", encoding="ascii") as fh:
            return int(fh.read().split()[1]) * _PAGE_SIZE
    except (OSError, ValueError, IndexError):
        return None


def _pss_bytes(pid) -> int | None:
    """Proportional set size of `pid` in bytes from /proc/<pid>/smaps_rollup.

    PSS shares each page's cost across the processes mapping it, so summing PSS
    over a process tree counts shared pages once. Falls back to RSS when
    smaps_rollup is unreadable (older kernel / permissions)."""
    try:
        with open(f"/proc/{pid}/smaps_rollup", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("Pss:"):
                    return int(line.split()[1]) * 1024  # kB -> bytes
    except (OSError, ValueError, IndexError):
        pass
    return _statm_rss_bytes(pid)


def _descendant_pids(root: int) -> list[int]:
    """PIDs of all descendants of `root` (children, grandchildren, ...)."""
    children: dict[int, list[int]] = {}
    try:
        entries = [e for e in os.listdir("/proc") if e.isdigit()]
    except OSError:
        return []
    for e in entries:
        try:
            with open(f"/proc/{e}/stat", encoding="ascii") as fh:
                data = fh.read()
            # "pid (comm) state ppid ..."; comm may hold spaces/parens
            after = data[data.rfind(")") + 2:].split()
            ppid = int(after[1])
        except (OSError, ValueError, IndexError):
            continue
        children.setdefault(ppid, []).append(int(e))

    out, stack = [], [root]
    while stack:
        for child in children.get(stack.pop(), []):
            out.append(child)
            stack.append(child)
    return out


def _tree_footprint_bytes() -> int | None:
    """Summed PSS of this process and all descendants, in bytes."""
    total, seen = 0, False
    for pid in [os.getpid(), *_descendant_pids(os.getpid())]:
        b = _pss_bytes(pid)
        if b is not None:
            total += b
            seen = True
    return total if seen else None


def _own_peak_rss_bytes() -> int | None:
    """This process's peak RSS (high-water mark since start), in bytes."""
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except (ImportError, OSError):
        return None
    return peak if sys.platform == "darwin" else peak * 1024  # macOS bytes, Linux KiB


def _cgroup_peak_bytes() -> int | None:
    """cgroup v2 memory.peak for this task, in bytes — only under SLURM.

    Off SLURM the cgroup is not scoped to this run (it may be a shared login
    session), so its peak would be meaningless; return None there."""
    if slurm_env() is None:
        return None
    try:
        with open("/proc/self/cgroup", encoding="ascii") as fh:
            rel = fh.read().strip().split("::", 1)[1]  # v2: "0::/path"
        with open(f"/sys/fs/cgroup{rel}/memory.peak", encoding="ascii") as fh:
            return int(fh.read().strip())
    except (OSError, ValueError, IndexError):
        return None


def _mb(nbytes) -> float | None:
    return None if nbytes is None else round(nbytes / (1024 * 1024), 1)


class _PeakMemorySampler:
    """Context manager giving the peak memory of the whole process tree.

    A daemon thread samples the summed-PSS footprint of this process and its
    descendants every `interval` seconds and keeps the maximum, so pool
    workers (separate processes) are included. On exit the own-RSS
    high-water mark and, under SLURM, the cgroup `memory.peak` are folded in.
    `peak_mb` is None only when no source is available (no /proc, no
    ``resource``)."""

    def __init__(self, interval: float = 0.05):
        """interval : seconds between samples of the process-tree footprint.

        Shorter intervals catch briefer allocation spikes at the cost of more
        /proc reads. The first sample is taken eagerly here, so a peak is
        available even for a block that exits before the thread first ticks.
        """
        self.interval = interval
        self._peak = _tree_footprint_bytes()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _sample(self) -> None:
        while not self._stop.wait(self.interval):
            f = _tree_footprint_bytes()
            if f is not None and (self._peak is None or f > self._peak):
                self._peak = f

    def __enter__(self) -> "_PeakMemorySampler":
        """Start the sampling thread and return self (read `peak_mb` after exit).

        The thread is only started when a first reading succeeded; if the
        platform offers no source, sampling is skipped and `peak_mb` stays None.
        """
        if self._peak is not None:
            self._thread = threading.Thread(target=self._sample, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        """Stop the thread and fold in the final high-water marks.

        exc : standard context-manager exception triple, ignored — the peak is
              recorded whether or not the block raised.

        Three last readings are merged with the sampled maximum: the current
        tree footprint, this process's own peak RSS, and (under SLURM) the
        cgroup `memory.peak`. These catch a spike that fell between two ticks.
        """
        if self._thread is not None:
            self._stop.set()
            self._thread.join()
        for candidate in (_tree_footprint_bytes(), _own_peak_rss_bytes(),
                          _cgroup_peak_bytes()):
            if candidate is not None and (self._peak is None or candidate > self._peak):
                self._peak = candidate

    @property
    def peak_mb(self) -> float | None:
        """Peak footprint in MiB, or None if no source was available.

        Meaningful once the `with` block has exited; reading it earlier gives
        the maximum seen so far.
        """
        return _mb(self._peak)


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #

def output_dir_for(cfg: dict) -> Path:
    """`<output_dir>/<experiment>_<name>` (output_dir may be absolute or repo-relative)."""
    base = Path(cfg["output_dir"])
    if not base.is_absolute():
        base = REPO_ROOT / base
    out = base / f"{cfg['experiment']}_{cfg['name']}"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _write_yaml(path: Path, obj) -> None:
    path.write_text(yaml.safe_dump(obj, sort_keys=False, default_flow_style=False),
                    encoding="utf-8")


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in keys})


def write_table(path: Path, rows: list[dict]) -> None:
    """Write flat rows to `path` as CSV. Union of keys, in first-seen order.

    For run-level tables a run script produces itself — e.g. an optimiser's
    per-iteration convergence trace.
    """
    _write_csv(Path(path), rows)


def _to_plain(obj):
    """Make numpy scalars/arrays YAML-safe."""
    import numpy as np

    if isinstance(obj, dict):
        return {k: _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_plain(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return _to_plain(obj.tolist())
    if isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #

@functools.lru_cache(maxsize=1)
def engine_commits() -> dict:
    r"""`{dist: "<commit>[-dirty]"}` for each editable dependency, cached per process.

    A flattened, one-line-per-engine view of `editable_dependency_commits()`, for
    stamping into every cell's `metrics.yaml`. Cached because it shells out to git
    and the answer cannot change inside a process: the modules are already
    imported, so the checkout that supplied them is fixed.
    """
    out = {}
    for dist, entry in editable_dependency_commits().items():
        commit = entry.get("commit")
        if not commit:
            out[dist] = f"unresolved: {entry.get('error', 'no commit')}"
            continue
        out[dist] = f"{commit[:8]}{'-dirty' if entry.get('dirty') else ''}"
    return out


def _execute_run(r: dict, outdir: Path, run_one) -> dict:
    """Run one sweep point, write runs/<run_id>/metrics.yaml, return a summary row."""
    run_dir = outdir / "runs" / r["run_id"]
    run_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    with _PeakMemorySampler() as mem:
        metrics = _to_plain(run_one(r["params"], run_dir))
    rt = round(time.perf_counter() - t0, 3)
    peak_mb = mem.peak_mb
    _write_yaml(run_dir / "metrics.yaml", {
        "run_id": r["run_id"],
        "axes": _to_plain(r["axes"]),
        "runtime_seconds": rt,
        "peak_memory_mb": peak_mb,
        # ⚠️ PER CELL, NOT ONLY PER EXPERIMENT. `metadata.yaml` records the
        # dependency commit once per experiment, but a result tree is not
        # written atomically: a re-run rewrites `runs/<key>/` one cell at a
        # time, and `sync_results.sh` rsyncs WITHOUT `--delete`. So a tree can
        # hold cells from two versions of the code at once while its single
        # `metadata.yaml` names only the latest, and old numbers can be read
        # as the re-run's. Stamping the commit into every cell makes each
        # number say which code produced it.
        #
        # `engine_commits` is a dict keyed by distribution, so adding a second
        # editable dependency needs no change here, and it is cached so the git
        # calls happen once per process rather than once per cell.
        "engine_commits": engine_commits(),
        "slurm": slurm_env(),
        "params": _to_plain(r["params"]),
        "metrics": metrics,
    })
    return {**_to_plain(r["axes"]), **metrics,
            "runtime_seconds": rt, "peak_memory_mb": peak_mb,
            **_engine_columns(engine_commits())}


def _engine_columns(commits: dict) -> dict:
    """`{"my-engine": "3b1e5731"}` -> `{"engine_my_engine": "3b1e5731"}`.

    Flat, CSV-safe columns, so `summary.csv` carries the engine identity too.
    ⚠️ `summary.csv` is what gets read for analysis -- a per-cell field that
    appears only in `runs/*/metrics.yaml` is a field nobody looks at.
    """
    return {f"engine_{k.replace('-', '_')}": v for k, v in (commits or {}).items()}


def _collect_rows(cfg: dict, outdir: Path):
    """Read per-run metrics.yaml back (in sweep order). Returns (rows, missing)."""
    rows, missing = [], []
    for r in expand_sweep(cfg):
        f = outdir / "runs" / r["run_id"] / "metrics.yaml"
        if not f.exists():
            missing.append(r["run_id"])
            continue
        d = yaml.safe_load(f.read_text(encoding="utf-8"))
        # ⚠️ Read the engine from the CELL, never from `engine_commits()` here.
        # `--collect` runs as its own SLURM job, possibly days after the cells and
        # in principle against a different checkout; stamping the collector's
        # engine onto someone else's results is precisely the mislabelling this
        # field exists to prevent. A cell written before this field existed gets
        # `unrecorded`, which is honest and greppable -- not the collector's SHA.
        recorded = d.get("engine_commits")
        if recorded is None:
            recorded = {k: "unrecorded" for k in _EDITABLE_DEPENDENCIES}
        rows.append({**(d.get("axes") or {}), **(d.get("metrics") or {}),
                     "runtime_seconds": d.get("runtime_seconds"),
                     "peak_memory_mb": d.get("peak_memory_mb"),
                     **_engine_columns(recorded)})
    return rows, missing


def _write_experiment_outputs(cfg, outdir, rows, missing, start, end, elapsed,
                              runs, status, error, peak_memory_mb=None) -> None:
    _write_yaml(outdir / "config.yaml", {k: v for k, v in cfg.items() if k != "_config_path"})
    if rows:
        _write_yaml(outdir / "summary.yaml", rows)
        _write_csv(outdir / "summary.csv", rows)
    _write_yaml(outdir / "metadata.yaml", {
        "experiment": cfg["experiment"],
        "name": cfg["name"],
        "description": cfg.get("description"),
        "script": cfg.get("script"),
        "config_path": cfg["_config_path"],
        "output_dir": str(outdir),
        "status": status,
        "error": error,
        "start_date": start.isoformat(timespec="seconds"),
        "end_date": end.isoformat(timespec="seconds"),
        "runtime_seconds": round(elapsed, 3),
        "peak_memory_mb": peak_memory_mb,
        "seed": cfg["base"].get("seed"),
        "n_runs": len(runs),
        "run_ids": [r["run_id"] for r in runs],
        "missing_runs": missing or None,
        "sweep": cfg.get("sweep"),
        "slurm_request": cfg.get("slurm"),
        **provenance(),
    })


def run_experiment(config_path, run_one, *, run_index: int | None = None,
                   collect: bool = False) -> Path:
    """Run an experiment.

    - default            : run every sweep point, then write the summary/metadata.
    - run_index=i        : run *only* run i (one SLURM array task); no summary.
    - collect=True       : run nothing; rebuild summary/metadata from runs/ on disk.

    Returns the experiment output directory."""
    cfg = load_config(config_path)
    outdir = output_dir_for(cfg)
    runs = expand_sweep(cfg)

    start = datetime.datetime.now().astimezone()
    t0 = time.perf_counter()

    print(f"experiment : {cfg['experiment']}_{cfg['name']}")
    print(f"output_dir : {outdir}")

    # --- collect-only (dependent job after a job array) ---------------------- #
    if collect:
        rows, missing = _collect_rows(cfg, outdir)
        end = datetime.datetime.now().astimezone()
        status = "completed" if not missing else "partial"
        _write_experiment_outputs(cfg, outdir, rows, missing, start, end,
                                  time.perf_counter() - t0, runs, status, None)
        print(f"collected {len(rows)}/{len(runs)} runs -> summary.yaml/csv  (status: {status})")
        if missing:
            print(f"missing: {missing}")
        return outdir

    # --- single array task -------------------------------------------------- #
    if run_index is not None:
        if not 0 <= run_index < len(runs):
            msg = f"--run-index {run_index} out of range (0..{len(runs) - 1})"
            raise IndexError(msg)
        r = runs[run_index]
        print(f"run        : {run_index + 1}/{len(runs)}  {r['run_id']}\n")
        _execute_run(r, outdir, run_one)
        print(f"\nwrote: {outdir / 'runs' / r['run_id']}/  "
              f"(run --collect to build the summary)")
        return outdir

    # --- all runs locally ---------------------------------------------------- #
    if cfg.get("description"):
        print(f"description: {' '.join(str(cfg['description']).split())}")
    print(f"runs       : {len(runs)}")

    rows, status, error = [], "completed", None
    try:
        for i, r in enumerate(runs, 1):
            print(f"\n--- run {i}/{len(runs)}: {r['run_id']} ---")
            rows.append(_execute_run(r, outdir, run_one))
    except Exception as exc:  # still record provenance + partial results
        status, error = "failed", "".join(traceback.format_exception_only(type(exc), exc)).strip()
        raise
    finally:
        end = datetime.datetime.now().astimezone()
        elapsed = time.perf_counter() - t0
        # whole-process-tree high-water mark, never below any single run's peak
        peaks = [_mb(_own_peak_rss_bytes()), _mb(_cgroup_peak_bytes())]
        peaks += [r.get("peak_memory_mb") for r in rows]
        peaks = [p for p in peaks if p is not None]
        peak_mb = max(peaks) if peaks else None
        _write_experiment_outputs(cfg, outdir, rows, None, start, end, elapsed,
                                  runs, status, error, peak_memory_mb=peak_mb)
        print(f"\nwrote: {outdir}/  (config.yaml, metadata.yaml, summary.yaml/csv, runs/)")
        mem = f"  peak: {peak_mb:.0f} MB" if peak_mb else ""
        print(f"status: {status}  runtime: {elapsed:.1f}s{mem}")

    return outdir


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def config_arg_parser(default_config: str | Path) -> argparse.ArgumentParser:
    """Standard CLI for a run script, defaulting to its canonical config."""
    p = argparse.ArgumentParser()
    p.add_argument("--config", "-c", default=str(default_config),
                   help="experiment YAML config (default: %(default)s)")
    p.add_argument("--run-index", type=int, default=None,
                   help="run only this sweep index (used by SLURM array tasks)")
    p.add_argument("--collect", action="store_true",
                   help="rebuild summary/metadata from runs/ without running anything")
    return p


def cli_main(default_config, run_one) -> int:
    """Standard entry point: parse --config/--run-index/--collect and run.

    ⚠️ Asserts the engine pin FIRST. Putting it here rather than in each script
    means no experiment can opt out by omission: a check each script has to
    remember to call ends up called by a few scripts and missing from the rest.
    """
    args = config_arg_parser(default_config).parse_args()
    assert_engine_pin()
    run_experiment(args.config, run_one, run_index=args.run_index, collect=args.collect)
    return 0


def load_benchmark_config(default_config):
    """Config loader for the internally-swept benchmark scripts.

    Those scripts run several sweeps in one process and write a custom CSV, so
    they do not fit the ``run_one``/``run_experiment`` model — but they must
    still be fully config-driven rather than baking constants into the source.
    This parses ``--config`` (ignoring unknown argv, so it is safe at module
    scope and under test runners), loads the YAML, and returns
    ``(cfg, out_dir)`` with ``out_dir = <output_dir>/<experiment>_<name>/``.

    Each script maps ``cfg`` onto its own module-level constants explicitly, so
    the config schema and the constants it feeds stay visible side by side.
    """
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--config", "-c", default=str(default_config))
    args, _ = p.parse_known_args()
    cfg = load_config(args.config)
    out_dir = REPO_ROOT / cfg["output_dir"] / f"{cfg['experiment']}_{cfg['name']}"
    return cfg, out_dir


@contextlib.contextmanager
def benchmark_run(cfg: dict, out_dir: Path):
    """Wrap an internally-swept benchmark so it records the same provenance as
    ``run_experiment`` — which those scripts otherwise skip entirely.

    Such scripts write a custom CSV instead of going through
    ``run_experiment``, so without this they produce **no** ``metadata.yaml``:
    no timing, no peak memory, no git commit, and — most costly on a cluster —
    no record of which node ran the job or how many CPUs it actually got.

    Writes ``<out_dir>/metadata.yaml`` on exit (including on failure, with
    ``status: failed`` and the traceback) containing wall-clock start/end and
    duration, peak memory of the whole process tree, the SLURM allocation
    (job id, node list, CPUs on node, memory), the CPU affinity actually
    granted, the git commit, and package versions.

    cfg     : the loaded config (for experiment/name/description/script).
    out_dir : the experiment's output directory, from ``load_benchmark_config``.

    Usage::

        with benchmark_run(_CFG, OUT_DIR):
            main()
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    start = datetime.datetime.now().astimezone()
    t0 = time.perf_counter()
    status, error = "completed", None
    sampler = _PeakMemorySampler()
    try:
        with sampler:
            yield
    except BaseException as exc:                       # noqa: BLE001 - re-raised below
        status, error = "failed", f"{type(exc).__name__}: {exc}"
        raise
    finally:
        write_benchmark_metadata(cfg, out_dir, start, t0,
                                 status=status, error=error,
                                 peak_mb=sampler.peak_mb)


def write_benchmark_metadata(cfg, out_dir, start, t0, *, status="completed",
                             error=None, peak_mb=None) -> Path:
    """Write a benchmark's ``metadata.yaml``; the body of ``benchmark_run``.

    Exposed separately for scripts that execute at *module* level and so cannot
    be wrapped in a ``with`` block — those register it with ``atexit`` instead.

    cfg     : the loaded config.
    out_dir : experiment output directory.
    start   : timezone-aware datetime captured before the work began.
    t0      : ``time.perf_counter()`` captured at the same moment.
    status  : "completed" or "failed".
    error   : short error string when status is "failed".
    peak_mb : peak process-tree memory, if a sampler was running.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Snapshot the exact config used, next to metadata.yaml. The benchmark scripts
    # bypass run_experiment (which writes config.yaml at experiment.py's sweep
    # path), so without this the result dir's config.yaml goes stale across re-runs.
    _write_yaml(out_dir / "config.yaml",
                {k: v for k, v in cfg.items() if k != "_config_path"})
    meta = {
        "experiment": cfg.get("experiment"),
        "name": cfg.get("name"),
        "description": cfg.get("description"),
        "script": cfg.get("script"),
        "kind": "benchmark",           # not a run_experiment sweep
        "status": status,
        "error": error,
        "start_date": start.isoformat(timespec="seconds"),
        "end_date": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "peak_memory_mb": peak_mb,
        "slurm_request": cfg.get("slurm"),
        **provenance(),
    }
    path = out_dir / "metadata.yaml"
    _write_yaml(path, _to_plain(meta))
    return path
