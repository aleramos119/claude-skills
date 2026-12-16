"""Submit an experiment to SLURM.

    python Code/run/submit.py --config <cfg.yaml>            # submit
    python Code/run/submit.py --config <cfg.yaml> --dry-run  # print, do not submit

A sweep of N runs is submitted as a **job array** of N tasks (one run each,
selected with ``--run-index $SLURM_ARRAY_TASK_ID``), followed by a dependent
"collect" job that rebuilds summary.yaml/csv + metadata.yaml from the run
folders. With ``slurm.array: false`` a single job runs all N runs serially.

The rendered scripts are written to ``<experiment_dir>/slurm/`` so the exact job
spec is archived next to the results.

The `slurm:` block of the config maps onto #SBATCH directives:

    slurm:
      partition: cpu
      time: "02:00:00"
      cpus_per_task: 8
      mem: 16G
      account: my_account
      array: true              # one task per sweep run
      max_concurrent: 10       # --array=0-(N-1)%10
      conda_env: base          # optional: conda activate <env>
      modules: [gcc/12]        # optional: module load ...
      extra_directives:        # optional: raw #SBATCH lines
        - "--exclusive"
"""

from __future__ import annotations

import argparse
import pathlib
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from common.experiment import REPO_ROOT, expand_sweep, load_config, output_dir_for  # noqa: E402

# slurm-config key -> sbatch flag
_DIRECTIVES = {
    "partition": "--partition",
    "time": "--time",
    "cpus_per_task": "--cpus-per-task",
    "mem": "--mem",
    "mem_per_cpu": "--mem-per-cpu",
    "account": "--account",
    "qos": "--qos",
    "nodes": "--nodes",
    "ntasks": "--ntasks",
    "gres": "--gres",
    "constraint": "--constraint",
    "nodelist": "--nodelist",
    "exclude": "--exclude",
    "mail_type": "--mail-type",
    "mail_user": "--mail-user",
}
# keys handled separately, not turned into directives
_CONTROL_KEYS = {"array", "max_concurrent", "conda_env", "conda_init", "modules",
                 "extra_directives", "env", "collect"}


def _preamble(slurm: dict) -> list[str]:
    """Environment setup lines placed at the top of every rendered job script.

    slurm : the config's ``slurm`` block. Relevant keys, in emission order:
        ``modules``     -> ``module load <m>`` per entry.
        ``conda_init``  -> ``source <path>``, for sites where ``conda`` is not
                           already on the batch shell's PATH (e.g.
                           ``/opt/conda/etc/profile.d/conda.sh``). Without it we
                           fall back to ``eval "$(conda shell.bash hook)"``,
                           which only works if conda is on PATH already.
        ``conda_env``   -> ``conda activate <env>``.
        ``env``         -> ``export K=V`` per entry (proxies, thread caps, ...).

    Each block is announced with an ``echo`` so a failed job's .out log shows
    how far setup got before dying.
    """
    lines = []
    for mod in slurm.get("modules", []) or []:
        lines.append(f"module load {mod}")
    if slurm.get("conda_env"):
        lines.append("echo 'Activating virtual environment'")
        if slurm.get("conda_init"):
            lines.append(f"source {slurm['conda_init']}")
        else:
            lines.append('eval "$(conda shell.bash hook)"')
        lines.append(f"conda activate {slurm['conda_env']}")
    env = slurm.get("env") or {}
    if env:
        lines.append("echo 'Setting environment variables'")
        for k, v in env.items():
            lines.append(f"export {k}={v}")
    return lines


def _directives(slurm: dict) -> list[str]:
    out = []
    for key, val in slurm.items():
        if key in _CONTROL_KEYS:
            continue
        flag = _DIRECTIVES.get(key)
        if flag is None:
            msg = (f"unknown slurm key '{key}'. Known: {sorted(_DIRECTIVES)}; "
                   f"use 'extra_directives' for raw #SBATCH lines.")
            raise ValueError(msg)
        out.append(f"#SBATCH {flag}={val}")
    for raw in slurm.get("extra_directives", []) or []:
        out.append(f"#SBATCH {raw}")
    return out


def render_array_script(cfg, outdir, n_runs) -> str:
    """Render the sbatch script that runs the sweep.

    cfg     : the loaded config. Uses `experiment` and `name` for the job name,
              `script` and `_config_path` for the command line, and the
              optional `slurm` block for the directives.
    outdir  : the experiment output directory; logs go to `<outdir>/slurm/`.
    n_runs  : number of sweep points, which sets the array range.

    Returns the script as a string. With `slurm.array` true (the default) and
    more than one run, this is a job array of `n_runs` tasks each invoking
    `--run-index $SLURM_ARRAY_TASK_ID`; otherwise it is a single job that runs
    every point serially. Log file names differ accordingly (`%A_%a` vs `%j`).
    """
    slurm = cfg.get("slurm", {}) or {}
    job = f"{cfg['experiment']}_{cfg['name']}"
    log = outdir / "slurm"
    use_array = bool(slurm.get("array", True)) and n_runs > 1

    lines = ["#!/bin/bash", f"#SBATCH --job-name={job}"]
    if use_array:
        limit = slurm.get("max_concurrent")
        rng = f"0-{n_runs - 1}" + (f"%{limit}" if limit else "")
        lines += [f"#SBATCH --array={rng}",
                  f"#SBATCH --output={log}/{job}_%A_%a.out",
                  f"#SBATCH --error={log}/{job}_%A_%a.err"]
    else:
        lines += [f"#SBATCH --output={log}/{job}_%j.out",
                  f"#SBATCH --error={log}/{job}_%j.err"]
    lines += _directives(slurm)
    lines += ["", "set -euo pipefail", *_preamble(slurm), "", f"cd {REPO_ROOT}", ""]
    cmd = f"python {cfg['script']} --config {cfg['_config_path']}"
    lines.append(f"{cmd} --run-index $SLURM_ARRAY_TASK_ID" if use_array else cmd)
    return "\n".join(lines) + "\n"


def render_collect_script(cfg, outdir) -> str:
    """Render the sbatch script for the dependent collect job.

    cfg    : the loaded config (same keys as `render_array_script`).
    outdir : the experiment output directory; logs go to `<outdir>/slurm/`.

    Returns the script as a string. The collect step only re-reads the
    per-run `metrics.yaml` files and rebuilds `summary.*` / `metadata.yaml`, so
    it keeps just the scheduling-relevant directives from the `slurm` block
    (partition, account, qos) and hardcodes a small resource request
    (10 minutes, 1 CPU, 2G) rather than inheriting the sweep's. The
    environment preamble is still shared, so the same interpreter is used.
    """
    slurm = cfg.get("slurm", {}) or {}
    job = f"{cfg['experiment']}_{cfg['name']}_collect"
    log = outdir / "slurm"
    lines = ["#!/bin/bash", f"#SBATCH --job-name={job}",
             f"#SBATCH --output={log}/{job}_%j.out",
             f"#SBATCH --error={log}/{job}_%j.err"]
    # a collect is cheap: keep only the scheduling-relevant directives
    keep = {k: v for k, v in slurm.items()
            if k in ("partition", "account", "qos") and k not in _CONTROL_KEYS}
    lines += _directives(keep)
    lines += ["#SBATCH --time=00:10:00", "#SBATCH --cpus-per-task=1", "#SBATCH --mem=2G"]
    lines += ["", "set -euo pipefail", *_preamble(slurm), "", f"cd {REPO_ROOT}", "",
              f"python {cfg['script']} --config {cfg['_config_path']} --collect"]
    return "\n".join(lines) + "\n"


def _sbatch(path: pathlib.Path, dependency: str | None = None) -> str:
    cmd = ["sbatch"]
    if dependency:
        cmd.append(f"--dependency=afterok:{dependency}")
    cmd.append(str(path))
    out = subprocess.check_output(cmd, text=True).strip()
    return out.split()[-1]  # "Submitted batch job <id>"


def main() -> int:
    """Render the job scripts and submit them, unless asked not to.

    Reads the CLI:
      --config / -c  experiment YAML config (required; must carry a `script`
                     key naming the runner to invoke).
      --dry-run      write and print the scripts, submit nothing.
      --no-collect   skip the dependent collect job.

    The scripts are always written to `<experiment_dir>/slurm/`, so the exact
    job spec is archived next to the results even on a dry run. The collect job
    is submitted with `afterok` on the array job, so it only runs if every task
    succeeded.

    Returns the process exit status: 0 on success or dry run, 1 when `sbatch`
    is not on PATH (the scripts having been written regardless, so they can be
    submitted by hand on the cluster).
    """
    p = argparse.ArgumentParser(description="Submit an experiment to SLURM.")
    p.add_argument("--config", "-c", required=True, help="experiment YAML config")
    p.add_argument("--dry-run", action="store_true", help="print the scripts, do not submit")
    p.add_argument("--no-collect", action="store_true",
                   help="skip the dependent collect job")
    args = p.parse_args()

    cfg = load_config(args.config)
    if "script" not in cfg:
        msg = f"config {args.config} has no 'script' key — required for submission"
        raise ValueError(msg)
    outdir = output_dir_for(cfg)
    (outdir / "slurm").mkdir(parents=True, exist_ok=True)
    n_runs = len(expand_sweep(cfg))

    array_sh = outdir / "slurm" / "submit.sh"
    array_sh.write_text(render_array_script(cfg, outdir, n_runs), encoding="utf-8")
    array_sh.chmod(0o755)

    # A dependent collect job only makes sense for run_experiment-style scripts,
    # which understand --collect. The internally-swept benchmark scripts
    # parse argv with parse_known_args and would silently IGNORE
    # --collect, re-running the whole multi-hour benchmark inside the 10-minute
    # collect job. Those configs set `slurm.collect: false`.
    want_collect = bool(cfg.get("slurm", {}).get("collect", True))
    collect_sh = None
    if not args.no_collect and want_collect:
        collect_sh = outdir / "slurm" / "collect.sh"
        collect_sh.write_text(render_collect_script(cfg, outdir), encoding="utf-8")
        collect_sh.chmod(0o755)

    print(f"experiment : {cfg['experiment']}_{cfg['name']}")
    print(f"runs       : {n_runs}")
    print(f"scripts    : {array_sh}" + (f", {collect_sh}" if collect_sh else ""))

    if args.dry_run:
        print(f"\n=== {array_sh} ===\n{array_sh.read_text()}")
        if collect_sh:
            print(f"=== {collect_sh} ===\n{collect_sh.read_text()}")
        print("(dry run — nothing submitted)")
        return 0

    if shutil.which("sbatch") is None:
        print("\nERROR: 'sbatch' not found — not on a SLURM cluster?\n"
              "The scripts above were still written; submit them there, or use --dry-run.",
              file=sys.stderr)
        return 1

    job_id = _sbatch(array_sh)
    print(f"submitted array job: {job_id}")
    if collect_sh:
        cid = _sbatch(collect_sh, dependency=job_id)
        print(f"submitted collect job: {cid} (afterok:{job_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
