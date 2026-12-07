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
"""Ratchet: no ``vultron/`` module grows past 500 lines (CS-18-005).

CS-18-005 makes an author split a module that mixes responsibilities once it
crosses :data:`~vultron.metadata.size_budgets.MODULE_LINE_LIMIT` lines; its
verification was a manual ``wc -l`` scan, so splits happened late, as large
rename PRs.  This module is the automated scan, over every ``.py`` file the
corpus lists under ``vultron/``, ``__init__.py`` included.  BTND-07-004
(``test/core/behaviors/test_btnd07_structure.py``) keeps its stricter rule
for BT ``nodes/`` leaves, which may never be exempt.

Whether a module *mixes* responsibilities is a judgment no line count makes,
so the check does not try.  Every module over the limit is either in the
to-split baseline (a ratchet owned by #7026) or in the pinned exemption set,
each entry with the reason it is one responsibility (CS-18-001); both live in
:mod:`test.architecture._oversize_modules`.  So:

- a module over the limit in neither set fails, and so does a renamed
  baseline module, whose old entry then names no file;
- an entry whose file is gone, or back within the limit, fails until it is
  removed, so the baseline only shrinks;
- a PR that grows a baseline module fails, compared with the merge base
  (:func:`~vultron.metadata.size_budgets.grown_since_base`), so no committed
  count races a concurrent PR (#3984).

Lines are counted as ``str.splitlines`` counts them, as BTND-07-004 does.
The reading cannot invent an offender; it misses a module that is not UTF-8,
which the corpus leaves out of every text query.

Specs: CS-18-001, CS-18-002, CS-18-005, BTND-07-004.
"""

import functools
from collections.abc import Iterable, Mapping

import pytest

from test.architecture import _corpus
from test.architecture._oversize_modules import (
    COHERENT_OVERSIZE_EXEMPTIONS,
    KNOWN_OVERSIZE_MODULES,
)
from vultron.metadata.size_budgets import (
    MODULE_LINE_LIMIT,
    grown_since_base,
    line_count,
)

_VULTRON = _corpus.REPO_ROOT / "vultron"

#: Modules known to be over the limit, so the scan is shown to reach them.
_LARGE_CONTROLS = (
    "vultron/errors.py",
    "vultron/core/models/csaf/_internal.py",
)


@functools.cache
def _line_counts() -> dict[str, int]:
    """``{repository-relative path: line count}`` for every listed module."""
    return {
        path.relative_to(_corpus.REPO_ROOT).as_posix(): line_count(source)
        for path, source in _corpus.all_sources(_VULTRON)
    }


def _oversize() -> dict[str, int]:
    return {
        rel: count
        for rel, count in _line_counts().items()
        if count > MODULE_LINE_LIMIT
    }


def test_the_scan_reaches_the_known_large_modules() -> None:
    """Guard against vacuity: a scan that found nothing would pass."""
    oversize = _oversize()
    missing = [rel for rel in _LARGE_CONTROLS if rel not in oversize]
    assert not missing, (
        f"The scan of {_VULTRON} did not find {missing} over "
        f"{MODULE_LINE_LIMIT} lines; check the corpus listing, or update "
        f"_LARGE_CONTROLS if these modules were split."
    )


@pytest.mark.spec("CS-18-001")
@pytest.mark.spec("CS-18-002")
@pytest.mark.spec("CS-18-005")
def test_no_new_module_over_the_line_limit() -> None:
    """A module over the limit MUST be in the baseline or the pinned set."""
    new = {
        rel: count
        for rel, count in sorted(_oversize().items())
        if rel not in KNOWN_OVERSIZE_MODULES
        and rel not in COHERENT_OVERSIZE_EXEMPTIONS
    }
    assert not new, (
        f"These modules are over the {MODULE_LINE_LIMIT}-line limit "
        f"(CS-18-005): {new}. Split each into a subpackage whose submodules "
        f"are grouped by concern, re-exporting its public names (CS-18-003; "
        f"notes/codebase-structure.md § Module Splits). Do not add it to "
        f"KNOWN_OVERSIZE_MODULES. Only a module that holds one "
        f"responsibility may go in COHERENT_OVERSIZE_EXEMPTIONS, with its "
        f"reason (CS-18-001)."
    )


@pytest.mark.spec("CS-18-005")
def test_no_pr_grows_a_baseline_module() -> None:
    """A baseline module MUST NOT gain lines: it shrinks toward its split."""
    growth = grown_since_base(
        KNOWN_OVERSIZE_MODULES, line_count, repo_root=_corpus.REPO_ROOT
    )
    if growth.skipped:
        pytest.skip(growth.skipped)
    assert not growth.grown, growth.failure_message(
        "lines",
        f"These modules are already over the {MODULE_LINE_LIMIT}-line limit "
        f"(CS-18-005), so a change may not grow them. Extract a concern into "
        f"a submodule before adding code (#7026 owns the splits).",
    )


def stale_entries(
    entries: Iterable[str], counts: Mapping[str, int]
) -> dict[str, int | str]:
    """Each entry that no longer names a module over the limit.

    The module was split or deleted (so its path is gone, ``"missing"``),
    renamed (gone under the old name), or shrunk to the limit or under it
    (its line count).  Each must leave its set, or the module could regrow
    back past the limit with nothing failing.
    """
    return {
        rel: counts.get(rel, "missing")
        for rel in sorted(entries)
        if counts.get(rel, 0) <= MODULE_LINE_LIMIT
    }


def test_a_split_shrunk_renamed_or_deleted_entry_is_stale() -> None:
    """Controls for :func:`stale_entries`, which the next test applies."""
    limit = MODULE_LINE_LIMIT
    counts = {
        "still_big.py": limit + 1,
        "shrunk_to_limit.py": limit,
        "shrunk_under.py": limit - 100,
        "renamed_to.py": limit + 50,
    }
    entries = {
        "still_big.py",
        "shrunk_to_limit.py",
        "shrunk_under.py",
        "renamed_from.py",
        "deleted.py",
    }
    assert stale_entries(entries, counts) == {
        "deleted.py": "missing",
        "renamed_from.py": "missing",
        "shrunk_to_limit.py": limit,
        "shrunk_under.py": limit - 100,
    }


@pytest.mark.spec("CS-18-005")
@pytest.mark.parametrize(
    ("name", "entries"),
    [
        ("KNOWN_OVERSIZE_MODULES", sorted(KNOWN_OVERSIZE_MODULES)),
        ("COHERENT_OVERSIZE_EXEMPTIONS", sorted(COHERENT_OVERSIZE_EXEMPTIONS)),
    ],
)
def test_every_entry_is_still_needed(name: str, entries: list[str]) -> None:
    """An entry whose module is gone or within the limit MUST be removed."""
    stale = stale_entries(entries, _line_counts())
    assert not stale, (
        f"Remove these {name} entries from "
        f"test/architecture/_oversize_modules.py: each module was split, "
        f"renamed or deleted (missing), or is now within the "
        f"{MODULE_LINE_LIMIT}-line limit, and a stale entry would let it "
        f"regrow unnoticed (path: line count): {stale}"
    )


@pytest.mark.spec("CS-18-001")
def test_every_exemption_states_a_reason() -> None:
    """A pinned module MUST say why it is one responsibility, and only once."""
    blank = [r for r, why in COHERENT_OVERSIZE_EXEMPTIONS.items() if not why]
    both = sorted(KNOWN_OVERSIZE_MODULES & COHERENT_OVERSIZE_EXEMPTIONS.keys())
    assert not blank, f"These exemptions state no reason: {blank}"
    assert not both, (
        f"These modules are both awaiting a split and pinned as coherent; "
        f"keep one entry: {both}"
    )


@pytest.mark.spec("BTND-07-004")
def test_no_behavior_tree_leaf_is_exempt() -> None:
    """BTND-07-004 caps every ``nodes/`` leaf, with no exemption."""
    leaves = sorted(
        rel
        for rel in (*KNOWN_OVERSIZE_MODULES, *COHERENT_OVERSIZE_EXEMPTIONS)
        if rel.startswith("vultron/core/behaviors/") and "/nodes/" in rel
    )
    assert not leaves, (
        f"BT nodes/ leaves may not be exempt from the line limit "
        f"(BTND-07-004); split them instead: {leaves}"
    )
