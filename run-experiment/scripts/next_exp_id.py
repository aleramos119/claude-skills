#!/usr/bin/env python3
"""Find the next free experiment ID, and the next variant sub-ID.

IDs are globally unique across the whole `Experiments/Config/` tree, so the next
ID is one more than the highest in use anywhere, never per folder. Gaps are not
reused: a number that was ever taken may still name a result directory or a note.

    python next_exp_id.py                       # next free exp_<ID>
    python next_exp_id.py --variant-of <name>   # also: next sub-ID for a variant of
                                                #   the experiment called <name>

Run from anywhere inside the project; the root is found from git, or pass --root.
The IDs in use are read from each config's `experiment:` field AND from file
names, and both are reported if they disagree, since either one silently
reusing a number is the failure this guards against.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

ID_FIELD = re.compile(r"^experiment:\s*['\"]?exp_(\d+)['\"]?\s*$", re.M)
NAME_FIELD = re.compile(r"^name:\s*['\"]?([^'\"\n#]+?)['\"]?\s*(#.*)?$", re.M)
FILE_ID = re.compile(r"^exp_(\d+)")


def project_root(explicit: str | None) -> pathlib.Path:
    if explicit:
        return pathlib.Path(explicit).expanduser().resolve()
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                       capture_output=True, text=True)
    if r.returncode == 0:
        return pathlib.Path(r.stdout.strip())
    return pathlib.Path.cwd()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="project root (default: git toplevel)")
    ap.add_argument("--variant-of", metavar="NAME",
                    help="base experiment name, e.g. solver_comparison")
    args = ap.parse_args()

    root = project_root(args.root)
    cfg_root = root / "Experiments" / "Config"
    if not cfg_root.is_dir():
        print(f"error: no Experiments/Config under {root}", file=sys.stderr)
        return 2

    used: dict[int, list[str]] = {}
    names: list[str] = []
    width = 4
    for cfg in sorted(cfg_root.rglob("exp_*.y*ml")):
        rel = str(cfg.relative_to(root))
        text = cfg.read_text(encoding="utf-8", errors="replace")
        m = ID_FIELD.search(text)
        f = FILE_ID.match(cfg.name)
        if m:
            used.setdefault(int(m.group(1)), []).append(rel)
            width = max(width, len(m.group(1)))
        if f:
            n = int(f.group(1))
            if rel not in used.get(n, []):
                used.setdefault(n, []).append(rel)
            if m and int(m.group(1)) != n:
                print(f"warning: {rel}: file name says exp_{f.group(1)} but "
                      f"`experiment:` says exp_{m.group(1)}", file=sys.stderr)
        nm = NAME_FIELD.search(text)
        if nm:
            names.append(nm.group(1).strip())

    for n, files in sorted(used.items()):
        if len(files) > 1:
            print(f"warning: exp_{n:0{width}d} is used by {len(files)} configs: "
                  + ", ".join(files), file=sys.stderr)

    nxt = (max(used) + 1) if used else 1
    print(f"next ID: exp_{nxt:0{width}d}   (highest in use: "
          f"{f'exp_{max(used):0{width}d}' if used else 'none'}, {len(used)} IDs in use)")

    if args.variant_of:
        base = args.variant_of
        pat = re.compile(rf"^{re.escape(base)}_(\d+)_")
        subs = [int(m.group(1)) for n in names if (m := pat.match(n))]
        has_base = base in names
        if not has_base and not subs:
            print(f"warning: no experiment named {base!r} found; check the name "
                  "(the `name:` field, without the exp_<ID>_ prefix)", file=sys.stderr)
        nxt_sub = max(subs + [1]) + 1   # the base experiment is 001
        print(f"next variant: exp_{nxt:0{width}d}_{base}_{nxt_sub:03d}_<param change>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
