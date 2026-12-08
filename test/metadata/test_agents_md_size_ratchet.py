#!/usr/bin/env python

#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""Ratchet: AGENTS.md files stay within their documented size targets.

``notes/agents-md-structure.md`` sets **400 lines** for root ``AGENTS.md`` and
**200 lines** for a per-directory one.  Those targets went unenforced, so root
reached 1166 lines — 2.9x its target — before anyone noticed (ISSUE-2954).

Size matters here because ``orient-agent`` loads root ``AGENTS.md`` at the start
of every workflow skill.  Past the point where an agent reliably reads it end to
end, additional pitfalls stop protecting against the mistakes they describe, so
an unbounded guidance file silently stops working while still costing context on
every session.

Two files are over the per-directory target and are recorded in
:data:`KNOWN_OVERAGE`.  Those ceilings may only be **lowered**: run the
``condense-agents-md`` skill on the file rather than raising its entry.
:func:`test_known_overage_ceilings_are_tight` enforces that — a ceiling above the
file's current size is slack the file could silently regrow into, which is the
same failure mode at a smaller scale.

Lines alone are the wrong unit.  Root held at ~399 lines from 2026-09-07 to
2026-12-07 while it grew from 23,956 to 34,749 bytes and its longest line from
773 to 2,002 characters: PRs packed new content into existing pitfall-table
cells, adding as many lines as they removed.  So every file also has a **byte
budget**: its line budget times the 88-character width markdownlint's
``MD013`` holds prose to outside ``docs/`` (:data:`LINE_LIMIT`), which is
35,200 bytes for root and 17,600 for a per-directory file.  Root has no
headroom by policy, so :func:`test_no_pr_grows_root_or_a_byte_overage` also
fails any pull request that grows root's bytes, or those of a file in
:data:`KNOWN_BYTE_OVERAGE`, since the merge base: the file can only shrink,
with no committed count for concurrent PRs to race on (#3984,
:mod:`vultron.metadata.size_budgets`).

Lives in ``test/metadata/`` alongside the other markdown and frontmatter checks
rather than in ``test/architecture/``, whose hygiene ratchet (TB-13-003) requires
file discovery to route through the Python-source corpus in ``_corpus.py``.

Source: ISSUE-2954, #6730.
"""

from pathlib import Path

import pytest

from vultron.metadata.line_length import LINE_LIMIT
from vultron.metadata.size_budgets import byte_size, grown_since_base

_REPO_ROOT = Path(__file__).parents[2]

ROOT_TARGET = 400
PER_DIRECTORY_TARGET = 200

# Per-directory files that predate this ratchet and exceed the 200-line target.
# Lower these as the files are condensed; never raise one.  Adding a new entry
# means the ratchet failed to do its job.
# owner: #3932
KNOWN_OVERAGE: dict[str, int] = {
    "vultron/core/AGENTS.md": 247,
    "vultron/core/behaviors/AGENTS.md": 202,
}

#: Each file's byte budget: its line budget at the MD013 width.
ROOT_BYTE_BUDGET = ROOT_TARGET * LINE_LIMIT
PER_DIRECTORY_BYTE_BUDGET = PER_DIRECTORY_TARGET * LINE_LIMIT

# Per-directory files over their byte budget when it was introduced (#6730).
# Paths only: no PR may grow one (the growth guard), and an entry back within
# budget must be removed.  Never add an entry: condense the file.
# owner: #3932
KNOWN_BYTE_OVERAGE: frozenset[str] = frozenset({"vultron/metadata/AGENTS.md"})

# Directories whose AGENTS.md files are agent-tooling copies, not repo guidance.
_EXCLUDED_DIRS = (".git", ".agents", ".claude", "node_modules", ".venv")


def _agents_md_files() -> list[Path]:
    return sorted(
        p
        for p in _REPO_ROOT.rglob("AGENTS.md")
        if not any(
            part in _EXCLUDED_DIRS for part in p.relative_to(_REPO_ROOT).parts
        )
    )


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def _byte_count(path: Path) -> int:
    return byte_size(path.read_text(encoding="utf-8"))


def test_discovery_finds_the_known_agents_md_files() -> None:
    """Discovery MUST be non-empty and include known members.

    ``_agents_md_files()`` runs at import time to build the parametrize list for
    :func:`test_per_directory_agents_md_within_target`.  An empty list makes that
    test a *skip* rather than a failure, so a layout change or an over-broad
    :data:`_EXCLUDED_DIRS` entry would silently delete the per-directory ratchet
    while leaving CI green.  This test is the guard against that vacuity.
    """
    found = {str(p.relative_to(_REPO_ROOT)) for p in _agents_md_files()}
    assert found, (
        "No AGENTS.md files discovered — the per-directory ratchet would "
        "silently collapse to a skip. Check _EXCLUDED_DIRS and the repo layout."
    )
    expected = {"AGENTS.md", "test/AGENTS.md", "specs/AGENTS.md"}
    assert expected <= found, (
        f"Discovery missed known files: {expected - found}"
    )


def test_root_agents_md_within_target() -> None:
    """Root AGENTS.md MUST stay at or below its documented 400-line target."""
    count = _line_count(_REPO_ROOT / "AGENTS.md")
    assert count <= ROOT_TARGET, (
        f"Root AGENTS.md is {count} lines, over the {ROOT_TARGET}-line target "
        f"documented in notes/agents-md-structure.md. Run the "
        f"condense-agents-md skill; do not raise the target here."
    )


@pytest.mark.parametrize(
    "rel_path",
    [
        pytest.param(
            str(p.relative_to(_REPO_ROOT)), id=str(p.relative_to(_REPO_ROOT))
        )
        for p in _agents_md_files()
        if p != _REPO_ROOT / "AGENTS.md"
    ],
)
def test_per_directory_agents_md_within_target(rel_path: str) -> None:
    """Each per-directory AGENTS.md stays within 200 lines, or its recorded ceiling."""
    count = _line_count(_REPO_ROOT / rel_path)
    ceiling = KNOWN_OVERAGE.get(rel_path, PER_DIRECTORY_TARGET)
    assert count <= ceiling, (
        f"{rel_path} is {count} lines, over its {ceiling}-line ceiling. "
        f"Run condense-agents-md on it — migrate content to notes/ or a "
        f"deeper per-directory AGENTS.md. Do not raise the ceiling."
    )


def test_known_overage_entries_are_still_needed() -> None:
    """A KNOWN_OVERAGE entry that no longer exceeds the target MUST be removed.

    Keeps the ratchet honest: once a file is condensed under 200 lines its
    exemption is stale and would silently permit regrowth back to the old
    ceiling.
    """
    stale = {
        rel: (_line_count(_REPO_ROOT / rel), ceiling)
        for rel, ceiling in KNOWN_OVERAGE.items()
        if (_REPO_ROOT / rel).exists()
        and _line_count(_REPO_ROOT / rel) <= PER_DIRECTORY_TARGET
    }
    assert not stale, (
        f"These files no longer exceed the {PER_DIRECTORY_TARGET}-line target; "
        f"remove their KNOWN_OVERAGE entries: {stale}"
    )


def test_known_overage_ceilings_are_tight() -> None:
    """A KNOWN_OVERAGE ceiling MUST NOT sit above its file's current size.

    Without this, the "may only be lowered" rule is unenforced between 201 and
    the recorded ceiling: a file condensed from 251 to 205 keeps its 251 entry
    and can silently regrow 46 lines.  Lowering the entry alongside the
    condensation is the whole ratchet.
    """
    slack = {
        rel: (count, ceiling)
        for rel, ceiling in KNOWN_OVERAGE.items()
        if (_REPO_ROOT / rel).exists()
        and (count := _line_count(_REPO_ROOT / rel)) < ceiling
    }
    assert not slack, (
        "These KNOWN_OVERAGE ceilings are above the file's current line count; "
        f"lower each entry to the current count (file: count, ceiling): {slack}"
    )


def test_known_overage_entries_exist() -> None:
    """A KNOWN_OVERAGE entry for a deleted or moved file MUST be removed."""
    missing = [rel for rel in KNOWN_OVERAGE if not (_REPO_ROOT / rel).exists()]
    assert not missing, (
        f"KNOWN_OVERAGE names files that do not exist: {missing}"
    )


def test_root_agents_md_within_byte_budget() -> None:
    """Root AGENTS.md MUST stay within its byte budget, whatever its lines."""
    size = _byte_count(_REPO_ROOT / "AGENTS.md")
    assert size <= ROOT_BYTE_BUDGET, (
        f"Root AGENTS.md is {size} bytes, over its {ROOT_BYTE_BUDGET}-byte "
        f"budget ({ROOT_TARGET} lines x {LINE_LIMIT} characters). Run the "
        f"condense-agents-md skill; do not widen lines to fit the line count."
    )


@pytest.mark.parametrize(
    "rel_path",
    [
        pytest.param(
            str(p.relative_to(_REPO_ROOT)), id=str(p.relative_to(_REPO_ROOT))
        )
        for p in _agents_md_files()
        if p != _REPO_ROOT / "AGENTS.md"
        and str(p.relative_to(_REPO_ROOT)) not in KNOWN_BYTE_OVERAGE
    ],
)
def test_per_directory_agents_md_within_byte_budget(rel_path: str) -> None:
    """Each per-directory AGENTS.md stays within its byte budget."""
    size = _byte_count(_REPO_ROOT / rel_path)
    assert size <= PER_DIRECTORY_BYTE_BUDGET, (
        f"{rel_path} is {size} bytes, over the {PER_DIRECTORY_BYTE_BUDGET}-"
        f"byte budget ({PER_DIRECTORY_TARGET} lines x {LINE_LIMIT} "
        f"characters). Condense it rather than packing longer lines; do not "
        f"add it to KNOWN_BYTE_OVERAGE."
    )


def test_byte_overage_entries_are_still_needed() -> None:
    """A KNOWN_BYTE_OVERAGE entry MUST name a file still over budget."""
    sizes = {
        rel: _byte_count(_REPO_ROOT / rel)
        if (_REPO_ROOT / rel).exists()
        else 0
        for rel in KNOWN_BYTE_OVERAGE
    }
    stale = {
        rel: size
        for rel, size in sizes.items()
        if size <= PER_DIRECTORY_BYTE_BUDGET
    }
    assert not stale, (
        f"Remove these KNOWN_BYTE_OVERAGE entries: each file is gone (0) or "
        f"within the {PER_DIRECTORY_BYTE_BUDGET}-byte budget: {stale}"
    )


def test_no_pr_grows_root_or_a_byte_overage() -> None:
    """Root and each byte overage MUST NOT gain bytes in a pull request.

    Root runs at its budget by policy (notes/agents-md-structure.md), so
    adding to it means trimming at least as many bytes as you add.
    """
    growth = grown_since_base(
        {"AGENTS.md", *KNOWN_BYTE_OVERAGE}, byte_size, repo_root=_REPO_ROOT
    )
    if growth.skipped:
        pytest.skip(growth.skipped)
    assert not growth.grown, growth.failure_message(
        "bytes",
        "Trim at least as many bytes as you add: move a write-up to the "
        "nearest notes/ file or per-directory AGENTS.md and shorten its "
        "index cell (condense-agents-md). Shifting text into longer lines "
        "does not help; the guard counts bytes, not lines.",
    )
