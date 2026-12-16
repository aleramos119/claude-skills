"""Guardrail: a method is not `tested` until a verification test says so.

The rule (CLAUDE.md, research protocol section 3): an implementation is verified
against an *independent* reference before the method is marked `tested` in
`Documentation/Methods/Method — Index.md` -- an analytic solution, an exact
small-size result, finite differences for a gradient, or a measured convergence
order. The registry entry's `Verification` field names that test.

What this checks, by parsing the registry (nothing is executed):

  1. Every entry has a well-formed ID (`M-<digits>`), and IDs are unique.
  2. Every entry has a status from the allowed set.
  3. Every `tested` entry names at least one test as
     `Code/tests/<file>.py::<test_name>`, the file exists, and the test function
     is defined in it.

What it cannot check is whether the named test really compares against an
independent reference -- that is a judgement, and the `Verification` field
must say which reference it is so a reader can make it.

Entries inside HTML comments (`<!-- ... -->`) are ignored, so a commented-out
template in the registry does not count. With no registry file the test is
skipped: the project may have been set up without `Documentation/`.
"""

from __future__ import annotations

import ast
import pathlib
import re

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
REGISTRY = REPO_ROOT / "Documentation" / "Methods" / "Method — Index.md"

STATUSES = {"established", "proposed", "approved", "implemented", "tested"}
ENTRY_HEADING = re.compile(r"^##\s+(M-\S+)\s+[—-]\s+(.+?)\s*$", re.M)
STATUS_LINE = re.compile(r"^\s*-\s*\*\*Status:\*\*\s*`?([A-Za-z ]+?)`?\s*$", re.M)
VERIFICATION_LINE = re.compile(r"^\s*-\s*\*\*Verification:\*\*(.*)$", re.M)
TEST_REF = re.compile(r"(Code/tests/[\w/]+\.py)::(\w+)")


def _entries() -> list[tuple[str, str, str]]:
    """(id, name, body) for every entry, HTML comments stripped."""
    text = re.sub(r"<!--.*?-->", "", REGISTRY.read_text(encoding="utf-8"), flags=re.S)
    heads = list(ENTRY_HEADING.finditer(text))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        out.append((m.group(1), m.group(2), text[m.end():end]))
    return out


def _defined_tests(path: pathlib.Path) -> set[str]:
    """Names of test functions in a file, at module level or inside a class."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
    return names


pytestmark = pytest.mark.skipif(not REGISTRY.exists(),
                                reason=f"no method registry at {REGISTRY}")


def test_entry_ids_are_well_formed_and_unique():
    ids = [eid for eid, _, _ in _entries()]
    bad = [eid for eid in ids if not re.fullmatch(r"M-\d+", eid)]
    assert not bad, f"method IDs must be M-<digits>: {bad}"
    dupes = sorted({eid for eid in ids if ids.count(eid) > 1})
    assert not dupes, (f"duplicate method IDs {dupes}: IDs are stable and never "
                       "reused -- give the new method the next free number")


def test_every_entry_has_a_known_status():
    problems = []
    for eid, name, body in _entries():
        m = STATUS_LINE.search(body)
        if m is None:
            problems.append(f"{eid} ({name}): no '- **Status:** ...' line")
        elif m.group(1).strip().lower() not in STATUSES:
            problems.append(f"{eid} ({name}): status {m.group(1).strip()!r} "
                            f"is not one of {sorted(STATUSES)}")
    assert not problems, "\n".join(problems)


def test_tested_methods_name_an_existing_verification_test():
    problems = []
    for eid, name, body in _entries():
        m = STATUS_LINE.search(body)
        if m is None or m.group(1).strip().lower() != "tested":
            continue
        v = VERIFICATION_LINE.search(body)
        refs = TEST_REF.findall(v.group(1)) if v else []
        if not refs:
            problems.append(
                f"{eid} ({name}) is `tested` but its Verification field names no test "
                "as `Code/tests/<file>.py::<test_name>`. Name the test that compares "
                "it against an independent reference, or set the status back to "
                "`implemented`.")
            continue
        for rel, func in refs:
            path = REPO_ROOT / rel
            if not path.exists():
                problems.append(f"{eid} ({name}): verification test file {rel} does not exist")
            elif func not in _defined_tests(path):
                problems.append(f"{eid} ({name}): {rel} defines no function {func!r}")
    assert not problems, "\n".join(problems)
