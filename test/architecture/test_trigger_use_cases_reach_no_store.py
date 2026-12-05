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
"""A trigger use case sets up its tree and hands it and the store to the bridge.

The rule (BT-15-001, BT-25-009, ADR-0195, ADR-0207): a trigger use case
neither reads nor writes the store outside its tree.  What its request names
by id — the executing actor, the case, a stored object — is found by a lookup
node at the front of the tree
(:mod:`vultron.core.behaviors.trigger_lookups`); the driving adapter has
already promoted the request's references to full ids (ADR-0032).  What it
stores — a report it authors, a peer it names — is written by a node of the
tree, after the lookups, so a request they refuse writes nothing.

The scan is :mod:`test.architecture._store_reach`'s, shared with the
received-side check, under :data:`_RULE`: a store under
``vultron/core/use_cases/triggers/`` may be kept, handed to ``BTBridge`` (the
runner, in ``_base/bt.py``), to ``super().__init__``, or to a callable defined
in the scanned modules whose own store parameters are checked in turn.  Every
other use is a site: a read, a write (``create``, ``save``, ``delete``,
``transaction`` …), the store kept under a local alias, or the store handed to
a helper outside the scan, which may write through it.  ``_helpers.py`` is not
scanned: it is the triggers' reading library, so a store handed to one of its
readers is a site of the caller, never of the helper.  The request models
(``requests/``, ``request_bodies/``) hold no store.  A node a trigger module
defines writes through the store its run carries, not a store parameter, so
its writes are the tree's.

The scan follows the store, so two things are out of its reach.  A call on
the TriggerActivityPort reads or writes through the adapter's own store, and
is a site of no trigger: the port is handed to the bridge, and its builders
are called from closures a node runs, which no scan of names can tell from a
call made outside the tree.  A load through the port before the run is still
a read outside the tree; #7012 makes the scan see one.  A store handed to
``BTBridge`` is never checked further, so a module that runs a second tree is
not a site here: one tree per act is BT-25-001's rule, held by review.

Every trigger is converted (Epic #6549), so the scan must find no read and no
write at all; there is no list of known sites to add to.  The scan is held to
the corpus it must cover: every trigger module but the unscanned ones, the
triggers converted last among them, and a read or a write put back into one
of those is found, so an empty result means "none reached", never "none
scanned".
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from test.architecture import _corpus
from test.architecture._store_reach import (
    StoreRule,
    corpus_store_attributes,
    definitions_in,
    store_uses,
)

_TRIGGERS_ROOT = (
    _corpus.REPO_ROOT / "vultron" / "core" / "use_cases" / "triggers"
)

#: The modules under ``triggers/`` that hold no trigger use case: the reading
#: library and the request models.
_NOT_SCANNED = ("_helpers.py", "requests", "request_bodies")

#: A trigger use case hands its store to the bridge, which runs its tree.
_RULE = StoreRule(
    package="vultron.core.use_cases.triggers",
    runner="BTBridge",
)

#: The triggers converted last (#6975): a scan that misses them misses the
#: shape every converted trigger shares.
_CONVERTED_LAST = frozenset(
    f"vultron/core/use_cases/triggers/embargo/{name}.py"
    for name in ("accept", "reject", "terminate", "withdraw")
)


def _trigger_modules() -> Iterator[tuple[Path, ast.AST]]:
    for path, tree in _corpus.all_trees(_TRIGGERS_ROOT):
        rel = path.relative_to(_TRIGGERS_ROOT)
        if rel.parts[0] not in _NOT_SCANNED:
            yield path, tree


def _site_keys(modules: list[tuple[Path, ast.AST]]) -> set[str]:
    definitions = definitions_in(tree for _, tree in modules)
    attributes = corpus_store_attributes((tree for _, tree in modules), _RULE)
    return {
        f"{path.relative_to(_corpus.REPO_ROOT).as_posix()}"
        f"::{use.function}::{use.shown}"
        for path, tree in modules
        for use in store_uses(
            tree,
            _corpus.package_of(path),
            _RULE,
            definitions=definitions,
            known_attributes=attributes,
        )
    }


@pytest.fixture(scope="module")
def modules() -> list[tuple[Path, ast.AST]]:
    scanned = list(_trigger_modules())
    assert scanned, f"corpus drifted: no module under {_TRIGGERS_ROOT}"
    assert any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == _RULE.runner
        for _, tree in scanned
        for n in ast.walk(tree)
    ), f"corpus drifted: no trigger module calls {_RULE.runner}"
    return scanned


@pytest.mark.spec("BT-15-001")
@pytest.mark.spec("BT-25-009")
def test_no_trigger_use_case_reaches_the_store_outside_its_tree(
    modules: list[tuple[Path, ast.AST]],
) -> None:
    """The scan finds no site: every trigger's tree finds what it reads and
    makes every write."""
    sites = sorted(_site_keys(modules))
    assert not sites, (
        "trigger use cases reaching the store outside their tree: find the"
        " value with a lookup node at the front of the tree (BT-25-009,"
        " vultron/core/behaviors/trigger_lookups.py), and make each write a"
        " node of the tree (BT-15-001):\n" + "\n".join(f"  {s}" for s in sites)
    )


@pytest.mark.spec("BT-25-009")
def test_the_scan_reads_the_triggers_converted_last(
    modules: list[tuple[Path, ast.AST]],
) -> None:
    """An empty result is about these modules, not a scan that skipped them."""
    scanned = {
        path.relative_to(_corpus.REPO_ROOT).as_posix() for path, _ in modules
    }
    missing = sorted(_CONVERTED_LAST - scanned)
    assert not missing, f"the scan no longer reads: {missing}"


@pytest.mark.spec("BT-15-001")
@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize(
    ("statement", "site"),
    [
        pytest.param(
            "self._case = self._dl.read(self._request.case_id)",
            "_Reverted._prepare::self._dl.read",
            id="a-read",
        ),
        pytest.param(
            "self._dl.save(self._request)",
            "_Reverted._prepare::self._dl.save",
            id="a-write",
        ),
    ],
)
def test_the_scan_finds_a_site_in_a_converted_trigger_reverted(
    modules: list[tuple[Path, ast.AST]], statement: str, site: str
) -> None:
    """Put a pre-run read or write back into a converted trigger and the scan
    sees it."""
    path = _corpus.REPO_ROOT / sorted(_CONVERTED_LAST)[0]
    reverted = _corpus.parse_inline(
        path.read_text(encoding="utf-8")
        + "\n\nclass _Reverted(SvcAcceptEmbargoUseCase):\n"
        "    def _prepare(self):\n"
        f"        {statement}\n"
    )
    sites = _site_keys(
        [(p, reverted if p == path else tree) for p, tree in modules]
    )
    assert any(site in s for s in sites), sites


# ---------------------------------------------------------------------------
# Detector self-tests on synthetic sources
# ---------------------------------------------------------------------------

_PKG = f"{_RULE.package}.fault"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "class Base:\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        self._dl = dl\n"
            "    def execute(self):\n"
            "        bridge = BTBridge(datalayer=self._dl)\n",
            [],
            id="kept-and-handed-to-the-bridge",
        ),
        pytest.param(
            "class UC(Base):\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        super().__init__(dl, request)\n"
            "class Base:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n",
            [],
            id="handed-to-a-base-in-the-package",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        self._case = self._dl.read_case(self._request.case_id)\n",
            ["UC._prepare::self._dl.read_case"],
            id="read-before-the-run",
        ),
        pytest.param(
            "from vultron.core.use_cases.triggers._helpers import (\n"
            "    resolve_case,\n"
            ")\n"
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        self._case = resolve_case(self._case_id, self._dl)\n",
            ["UC._prepare::resolve_case(self._case_id, self._dl)"],
            id="handed-to-a-reader-outside-the-scan",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        dl = self._dl\n",
            ["UC._prepare::dl = self._dl"],
            id="aliased",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        self._dl.create(self._record)\n",
            ["UC._prepare::self._dl.create"],
            id="a-write-before-the-run",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _handle_result(self):\n"
            "        with self._dl.transaction():\n"
            "            pass\n",
            ["UC._handle_result::self._dl.transaction"],
            id="a-transaction-after-the-run",
        ),
        pytest.param(
            "def _record(dl, record):\n"
            "    dl.save(record)\n"
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        _record(self._dl, self._record)\n",
            ["_record::dl.save"],
            id="a-write-through-a-helper-in-the-package",
        ),
        pytest.param(
            "from vultron.core.services.records import store_record\n"
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        store_record(self._dl, self._record)\n",
            ["UC._prepare::store_record(self._dl, self._record)"],
            id="a-write-through-a-helper-outside-the-scan",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        store = self._dl\n"
            "        store.delete(self._id)\n",
            ["UC._prepare::store = self._dl"],
            id="a-write-through-a-local-alias",
        ),
        pytest.param(
            "class _Leaf(Node):\n"
            "    def update(self):\n"
            "        self.datalayer.save(self._record)\n",
            [],
            id="a-node-writes-through-its-run",
        ),
        pytest.param(
            "class _Leaf(Node):\n"
            "    def __init__(self, case_id: str):\n"
            "        self._case_id = case_id\n"
            "    def update(self):\n"
            "        return self._case_id.strip()\n",
            [],
            id="a-constructor-first-parameter-is-no-store",
        ),
    ],
)
def test_detector(source: str, expected: list[str]) -> None:
    assert [
        f"{use.function}::{use.shown}"
        for use in store_uses(_corpus.parse_inline(source), _PKG, _RULE)
    ] == expected
