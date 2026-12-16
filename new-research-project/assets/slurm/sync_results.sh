#!/usr/bin/env bash
#
# sync_results.sh — pull experiment results from the cluster to this machine.
#
# Experiments run on the cluster (see Code/run/submit.py); their outputs land in
# <remote>/Experiments/Results/. This copies that tree down into the matching
# local Experiments/Results/ with rsync — incremental, resumable, compressed.
# Only Results/ is pulled: Config/ is the source of truth locally (edited here,
# pushed via git), so it is never overwritten from the cluster. Scratch
# directories (tmp*/) are skipped — see the --exclude note at the bottom.
#
# Usage:
#   Code/run/sync_results.sh [options] [SUBPATH]
#
#   SUBPATH        optional path under Results/ to limit the sync, e.g.
#                  model_fitting/exp_0006_baseline
#
# Options:
#   -n, --dry-run  show what would transfer, change nothing (do this first)
#       --analysis-only
#                  skip the raw arrays (*.npy, *.npz) and pull only what you
#                  read or re-plot: CSVs, YAML, metadata, plots, logs. This is
#                  often a small fraction of the full tree. Use it
#                  when you want an experiment's RESULTS on a laptop; the arrays
#                  stay on the machine that produced them and can be fetched
#                  later for one experiment with a SUBPATH.
#       --delete   also delete local files absent on the cluster (mirror). Off
#                  by default so results generated/committed locally are safe.
#       --replace  SUBPATH must be given: move the local copy of SUBPATH aside to
#                  SUBPATH.replaced-<timestamp> (nothing is deleted), then pull a
#                  fresh copy. For an experiment re-run on the cluster, where a
#                  merge would mix files of the old and the new run.
#       --host H   remote ssh host (see host_base)         (default: cluster)
#       --remote P override the remote Experiments dir
#   -h, --help     show this help
#
# Stale-tree guard: with a SUBPATH (and no --replace / --delete), the sync first
# lists cluster-written files (runs/, summary.*, metadata.yaml, config.yaml) that
# exist here but no longer on the cluster; local analysis outputs (analysis.csv,
# plots/) are not counted. A plain sync keeps such files,
# so the local tree would mix two runs; the guard prints them and points at
# --replace. It does not stop the sync (local-only files can be intentional).
#
set -euo pipefail

# --- defaults --------------------------------------------------------------- #
# The repo lives at a different path on each remote, so REMOTE_BASE is derived
# from REMOTE_HOST below (after arg parsing, so --host is taken into account).
#
# ⚠️ EDIT host_base() BEFORE FIRST USE. The paths below are a guess built from
# this project's folder name; nothing has verified that they exist on the
# remote. Run with --dry-run once and check what rsync reports before trusting
# a sync, and add a new machine by adding a case branch.
REMOTE_PROJECT="__REMOTE_PROJECT__"   # <area>/<project>, as it is on the remote
REMOTE_HOST="__REMOTE_HOST__"
REMOTE_BASE=""          # empty => derive from REMOTE_HOST; --remote overrides

host_base() {
  case "$1" in
    cluster) echo "${HOME}/${REMOTE_PROJECT}/Experiments" ;;
    *)       return 1 ;;
  esac
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
LOCAL_BASE="${REPO_ROOT}/Experiments"

usage() { sed -n '3,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; }

# --- args ------------------------------------------------------------------- #
DRY_RUN=()
DELETE=()
REPLACE=0
SUBPATH=""
ANALYSIS_ONLY=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    -n|--dry-run) DRY_RUN=(--dry-run); shift ;;
    --analysis-only) ANALYSIS_ONLY=1;  shift ;;
    --delete)     DELETE=(--delete);   shift ;;
    --replace)    REPLACE=1;           shift ;;
    --host)       REMOTE_HOST="${2:?--host needs a value}"; shift 2 ;;
    --remote)     REMOTE_BASE="${2:?--remote needs a value}"; shift 2 ;;
    -h|--help)    usage; exit 0 ;;
    --)           shift; break ;;
    -*)           echo "unknown option: $1" >&2; usage; exit 2 ;;
    *)            SUBPATH="$1"; shift ;;
  esac
done

command -v rsync >/dev/null || { echo "error: rsync not found on PATH" >&2; exit 1; }

# Resolve the remote path for this host, unless --remote gave one explicitly.
if [[ -z "${REMOTE_BASE}" ]]; then
  REMOTE_BASE="$(host_base "${REMOTE_HOST}")" || {
    echo "error: no remote path known for host '${REMOTE_HOST}'" >&2
    echo "       known hosts: cluster — or pass --remote <path>" >&2
    exit 2
  }
fi

# strip any leading/trailing slashes from the optional subpath
SUBPATH="${SUBPATH#/}"; SUBPATH="${SUBPATH%/}"

# trailing slash on SRC copies the *contents* of Results/ into DST/
SRC="${REMOTE_HOST}:${REMOTE_BASE}/Results/${SUBPATH:+${SUBPATH}/}"
DST="${LOCAL_BASE}/Results/${SUBPATH:+${SUBPATH}/}"

if [[ ${REPLACE} -eq 1 ]]; then
  [[ -n "${SUBPATH}" ]] || { echo "error: --replace needs a SUBPATH (one experiment dir)" >&2; exit 2; }
  [[ ${#DELETE[@]} -eq 0 ]] || { echo "error: --replace and --delete are exclusive" >&2; exit 2; }
  if [[ -e "${DST%/}" ]]; then
    ASIDE="${DST%/}.replaced-$(date +%Y%m%d-%H%M%S)"
    if [[ ${#DRY_RUN[@]} -gt 0 ]]; then
      echo "  (dry run) would move ${DST%/} -> ${ASIDE}"
    else
      mv "${DST%/}" "${ASIDE}"
      echo "  moved the local copy aside: ${ASIDE}"
    fi
  fi
elif [[ -n "${SUBPATH}" && ${#DELETE[@]} -eq 0 && -d "${DST}" ]]; then
  # files present here but gone on the cluster: a merge would keep them
  STALE="$(rsync -an --delete --itemize-changes "${SRC}" "${DST}" 2>/dev/null \
           | sed -n 's/^\*deleting *//p' \
           | grep -E '(^|/)(runs/|summary\.|metadata\.yaml$|config\.yaml$)' || true)"
  if [[ -n "${STALE}" ]]; then
    N_STALE="$(printf '%s\n' "${STALE}" | wc -l)"
    echo "WARNING: ${N_STALE} local file(s) under ${SUBPATH} are not on the cluster" >&2
    echo "         (a re-run there?); a plain sync keeps them and mixes two runs:" >&2
    printf '%s\n' "${STALE}" | head -10 | sed 's/^/           /' >&2
    [[ ${N_STALE} -gt 10 ]] && echo "           ..." >&2
    echo "         Pull a clean copy with --replace (moves the local one aside)." >&2
  fi
fi

mkdir -p "${DST}"

echo "rsync  ${SRC}"
echo "    -> ${DST}"
[[ ${#DRY_RUN[@]} -gt 0 ]] && echo "  (dry run — nothing will be written)"
[[ ${#DELETE[@]}  -gt 0 ]] && echo "  (--delete — local files absent on the cluster WILL be removed)"

# -a archive, -z compress, -h human sizes, --partial resume interrupted files,
# --info=progress2 whole-transfer progress bar, --stats end-of-run summary.
#
# --exclude 'tmp*/': scratch, not results. Code that streams large intermediate
# state to disk should put it in a `tempfile.mkdtemp` directory under the run
# dir; when a job is killed or times out that directory survives. Such scratch
# can dominate the tree by size while carrying nothing to analyse, and a plain
# sync would try to copy all of it. Nothing reads it on another machine -- it
# is an intermediate of one run.
EXCLUDES=(--exclude 'tmp*/')
if [[ ${ANALYSIS_ONLY} -eq 1 ]]; then
  # The two array formats this project writes. Everything else a run produces
  # (summary.csv, per-run metrics.yaml, metadata.yaml, config.yaml, plots,
  # slurm logs) is small and is what analysis and re-plotting actually read.
  EXCLUDES+=(--exclude '*.npy' --exclude '*.npz')
  echo "  (--analysis-only — raw arrays *.npy and *.npz are NOT pulled)"
fi

exec rsync -azh --partial --info=progress2 --stats \
  "${EXCLUDES[@]}" \
  "${DRY_RUN[@]}" "${DELETE[@]}" \
  "${SRC}" "${DST}"
