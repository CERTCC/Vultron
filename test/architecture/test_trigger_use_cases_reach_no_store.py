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

The trigger port is a store too, under :data:`_PORT_RULE`: its loader
reads the received archive and its builders read and write through the
adapter's own store (ADR-0149).  It may be kept, handed to the bridge or to
``super().__init__``, or asked whether it is there (``is None``), and a
lookup node loads through the port its run carries
(``ReceivedActivityLookupNode``).  A builder the tree runs calls it too: a
function the use case hands its tree as ``activity_builder=``, the one
keyword ``sender_side_bt`` and the embargo trees take a builder through, is
the tree's, never a site, and so is whatever only such a builder calls
(:func:`~test.architecture._store_reach.tree_run_functions`).  Every other
use — a load in ``_prepare``, in a ``key=`` lambda or a mapped function
there, in a builder's decorator or default argument (which run where its
``def`` does), a handed-on method also called through ``super()``, its
class or ``getattr``, the port handed to a reader, or kept in a local the
scan cannot follow — is a site.  A store handed to ``BTBridge``
is never checked further, so a module that runs a second tree is not a
site here: one tree per act is BT-25-001's rule, held by review.

Every trigger is converted (Epic #6549), so the scan must find no read and no
write at all; there is no list of known sites to add to.  The scan is held to
the corpus it must cover: every trigger module but the unscanned ones, the
triggers converted last among them, and a read, a write or a port load put
back into one of those is found, so an empty result means "none reached",
never "none scanned".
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
    tree_run_functions,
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

#: The trigger port, followed as a store: a load or a build through it
#: outside the tree reads or writes the adapter's store (ADR-0149).
_PORT_RULE = StoreRule(
    package=_RULE.package,
    runner=_RULE.runner,
    names=frozenset({"trigger_activity"}),
    annotations=("TriggerActivityPort", "ReceivedActivityLoader"),
    builders=frozenset({"activity_builder"}),
)

#: The store and the port, each checked by its own rule.
_RULES = (_RULE, _PORT_RULE)

#: The module the reverted-trigger cases put a site back into.
_REVERTED = "vultron/core/use_cases/triggers/embargo/accept.py"

#: The triggers converted last (#6975, #7012): a scan that misses them
#: misses the shape every converted trigger shares.
_CONVERTED_LAST = frozenset(
    {
        *(
            f"vultron/core/use_cases/triggers/embargo/{name}.py"
            for name in ("accept", "reject", "terminate", "withdraw")
        ),
        "vultron/core/use_cases/triggers/full_case_invite.py",
    }
)


def _trigger_modules() -> Iterator[tuple[Path, ast.AST]]:
    for path, tree in _corpus.all_trees(_TRIGGERS_ROOT):
        rel = path.relative_to(_TRIGGERS_ROOT)
        if rel.parts[0] not in _NOT_SCANNED:
            yield path, tree


def _site_keys(modules: list[tuple[Path, ast.AST]]) -> set[str]:
    trees = [tree for _, tree in modules]
    definitions = definitions_in(trees)
    tree_run = tree_run_functions(trees, _PORT_RULE.builders)
    return {
        f"{path.relative_to(_corpus.REPO_ROOT).as_posix()}"
        f"::{use.function}::{use.shown}"
        for rule in _RULES
        for attributes in [corpus_store_attributes(trees, rule)]
        for path, tree in modules
        for use in store_uses(
            tree,
            _corpus.package_of(path),
            rule,
            definitions=definitions,
            known_attributes=attributes,
            tree_run=tree_run,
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
    """The scan finds no site: every trigger's tree finds what it reads,
    through the store or the trigger port, and makes every write."""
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
        pytest.param(
            "self._held = self._trigger_activity.load_received_activity("
            "self._request.invite_id)",
            "_Reverted._prepare::self._trigger_activity.load_received_activity",
            id="a-trigger-port-load",
        ),
        pytest.param(
            "self._held = read_received_activity(self._factory, 'x')",
            "_Reverted._prepare::read_received_activity(self._factory, 'x')",
            id="the-trigger-port-handed-to-a-reader",
        ),
    ],
)
def test_the_scan_finds_a_site_in_a_converted_trigger_reverted(
    modules: list[tuple[Path, ast.AST]], statement: str, site: str
) -> None:
    """Put a pre-run read, write or port load back into a converted trigger
    and the scan sees it."""
    path = _corpus.REPO_ROOT / _REVERTED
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
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        if self._dl is None:\n"
            "            raise RuntimeError('no store')\n",
            [],
            id="a-presence-check-reads-nothing",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        if self._dl is self._other or self._dl == None:\n"
            "            raise RuntimeError('a store compared')\n",
            [
                "UC._prepare::self._dl == None",
                "UC._prepare::self._dl is self._other",
            ],
            id="a-compare-with-anything-but-none-is-a-site",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _build_tree(self):\n"
            "        def _build(manager):\n"
            "            return self._dl.read(manager)\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            ["UC._build_tree._build::self._dl.read"],
            id="a-closure-reading-the-store-is-still-a-site",
        ),
    ],
)
def test_detector(source: str, expected: list[str]) -> None:
    assert [
        f"{use.function}::{use.shown}"
        for use in store_uses(_corpus.parse_inline(source), _PKG, _RULE)
    ] == expected


_PORT_INIT = (
    "class UC:\n"
    "    def __init__(self, dl, request, trigger_activity=None):\n"
    "        self._trigger_activity = trigger_activity\n"
)


@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            _PORT_INIT + "    def execute(self):\n"
            "        if self._trigger_activity is None:\n"
            "            raise RuntimeError('no port')\n"
            "        self._factory = self._trigger_activity\n"
            "        BTBridge(trigger_activity=self._factory)\n",
            [],
            id="kept-checked-and-handed-to-the-bridge",
        ),
        pytest.param(
            "class UC(Base):\n"
            "    def __init__(self, dl, request, trigger_activity=None):\n"
            "        super().__init__(dl, request, trigger_activity)\n"
            "class Base:\n"
            "    def __init__(self, dl, request, trigger_activity=None):\n"
            "        self._trigger_activity = trigger_activity\n",
            [],
            id="handed-to-a-base-in-the-package",
        ),
        pytest.param(
            _PORT_INIT + "    def _prepare(self):\n"
            "        self._held = self._trigger_activity.load_received_activity(\n"
            "            self._request.invite_id\n"
            "        )\n",
            ["UC._prepare::self._trigger_activity.load_received_activity"],
            id="a-load-before-the-run",
        ),
        pytest.param(
            "from vultron.core.services.received_activity import (\n"
            "    read_received_activity,\n"
            ")\n" + _PORT_INIT + "    def _prepare(self):\n"
            "        self._held = read_received_activity(\n"
            "            self._trigger_activity, self._id\n"
            "        )\n",
            [
                "UC._prepare::read_received_activity(self._trigger_activity, self._id)"
            ],
            id="handed-to-a-reader-outside-the-scan",
        ),
        pytest.param(
            _PORT_INIT + "    def _execute_act(self):\n"
            "        factory = self._trigger_activity\n"
            "        def _build(manager):\n"
            "            return factory.offer(manager)\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            ["UC._execute_act::factory = self._trigger_activity"],
            id="aliased-in-a-local",
        ),
        pytest.param(
            _PORT_INIT + "    @property\n"
            "    def _loader(self):\n"
            "        return self._trigger_activity\n"
            "    def _prepare(self):\n"
            "        self._held = read_received_activity(self._loader, self._id)\n",
            ["UC._prepare::read_received_activity(self._loader, self._id)"],
            id="handed-out-by-a-property-and-loaded-before-the-run",
        ),
        pytest.param(
            _PORT_INIT + "    def _build_tree(self):\n"
            "        def _build(manager):\n"
            "            return self._trigger_activity.offer(manager)\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            [],
            id="a-build-in-a-closure-the-tree-runs",
        ),
        pytest.param(
            _PORT_INIT + "    def _build_tree(self):\n"
            "        return sender_side_bt(\n"
            "            activity_builder=lambda m: self._trigger_activity.offer(m)\n"
            "        )\n",
            [],
            id="a-build-in-a-lambda-the-tree-runs",
        ),
        pytest.param(
            _PORT_INIT + "    def _build(self, manager):\n"
            "        return self._trigger_activity.offer(manager)\n"
            "    def _build_tree(self):\n"
            "        return sender_side_bt(activity_builder=self._build)\n",
            [],
            id="a-build-in-a-method-handed-to-the-tree",
        ),
        pytest.param(
            _PORT_INIT
            + "    def _build_act(self, port: TriggerActivityPort, m):\n"
            "        return port.offer(m)\n"
            "    def _build_tree(self):\n"
            "        def _build(manager):\n"
            "            return self._build_act(self._trigger_activity, manager)\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            [],
            id="handed-to-a-method-only-the-tree-runs",
        ),
        pytest.param(
            _PORT_INIT + "    def _build(self, manager):\n"
            "        return self._trigger_activity.offer(manager)\n"
            "    def _prepare(self):\n"
            "        self._built = self._build(self._request.manager)\n",
            ["UC._build::self._trigger_activity.offer"],
            id="a-build-in-a-method-called-before-the-run",
        ),
        pytest.param(
            _PORT_INIT + "    def _build_tree(self):\n"
            "        def _build(manager):\n"
            "            return self._trigger_activity.offer(manager)\n"
            "        self._built = _build(self._request.manager)\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            ["UC._build_tree._build::self._trigger_activity.offer"],
            id="a-closure-also-called-before-the-run",
        ),
        pytest.param(
            _PORT_INIT + "    def _prepare(self):\n"
            "        self._held = sorted(\n"
            "            self._ids,\n"
            "            key=lambda i: self._trigger_activity.load_received_activity(i),\n"
            "        )\n",
            ["UC._prepare::self._trigger_activity.load_received_activity"],
            id="a-load-in-a-key-lambda-before-the-run",
        ),
        pytest.param(
            _PORT_INIT + "    def _prepare(self):\n"
            "        self._held = (lambda: self._trigger_activity.load(self._id))()\n",
            ["UC._prepare::self._trigger_activity.load"],
            id="a-lambda-called-on-the-spot",
        ),
        pytest.param(
            _PORT_INIT + "    def _prepare(self):\n"
            "        def _load(i):\n"
            "            return self._trigger_activity.load(i)\n"
            "        self._held = list(map(_load, self._ids))\n",
            ["UC._prepare._load::self._trigger_activity.load"],
            id="a-nested-function-mapped-before-the-run",
        ),
        pytest.param(
            _PORT_INIT + "    def _load(self, i):\n"
            "        return self._trigger_activity.load(i)\n"
            "    def _prepare(self):\n"
            "        self._held = list(map(self._load, self._ids))\n",
            ["UC._load::self._trigger_activity.load"],
            id="a-method-mapped-before-the-run",
        ),
        pytest.param(
            "def _offer(trigger_activity, manager):\n"
            "    return trigger_activity.offer(manager)\n"
            + _PORT_INIT
            + "    def _build_tree(self):\n"
            "        def _build(manager):\n"
            "            return _offer(self._trigger_activity, manager)\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            [],
            id="a-module-helper-only-the-tree-runs",
        ),
        pytest.param(
            "def _offer(trigger_activity, manager):\n"
            "    return trigger_activity.offer(manager)\n"
            + _PORT_INIT
            + "    def _prepare(self):\n"
            "        self._built = _offer(self._trigger_activity, self._m)\n",
            ["_offer::trigger_activity.offer"],
            id="a-module-helper-called-before-the-run",
        ),
        pytest.param(
            _PORT_INIT + "    def _build_tree(self):\n"
            "        def _build(manager):\n"
            "            def _inner():\n"
            "                return self._trigger_activity.offer(manager)\n"
            "            return _inner()\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            [],
            id="nested-in-a-closure-the-tree-runs",
        ),
        pytest.param(
            _PORT_INIT + "    def _prepare(self):\n"
            "        def _ping(n):\n"
            "            return _pong(n) if n else self._trigger_activity.load(n)\n"
            "        def _pong(n):\n"
            "            return _ping(n - 1)\n"
            "        self._held = _ping(2)\n",
            ["UC._prepare._ping::self._trigger_activity.load"],
            id="a-call-cycle-hands-nothing-on",
        ),
        pytest.param(
            _PORT_INIT + "    def _ping(self, n):\n"
            "        return self._pong(n) if n else self._trigger_activity.load(n)\n"
            "    def _pong(self, n):\n"
            "        return self._ping(n - 1)\n",
            ["UC._ping::self._trigger_activity.load"],
            id="a-cycle-only-its-own-members-call-is-not-the-trees",
        ),
        pytest.param(
            _PORT_INIT + "    @property\n"
            "    def _build(self):\n"
            "        return self._trigger_activity.load(self._id)\n"
            "    def _build_tree(self):\n"
            "        return sender_side_bt(activity_builder=self._build)\n",
            ["UC._build::self._trigger_activity.load"],
            id="a-property-handed-on-runs-before-the-run",
        ),
        pytest.param(
            _PORT_INIT + "    def _prepare(self):\n"
            "        if self._trigger_activity == None:\n"
            "            raise RuntimeError('no port')\n",
            ["UC._prepare::self._trigger_activity == None"],
            id="an-equality-compare-is-no-presence-check",
        ),
        pytest.param(
            _PORT_INIT + "    def _build_tree(self):\n"
            "        @wrap(self._trigger_activity.load(self._id))\n"
            "        def _build(manager):\n"
            "            return [manager]\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            ["UC._build_tree::self._trigger_activity.load"],
            id="a-builders-decorator-runs-before-the-run",
        ),
        pytest.param(
            _PORT_INIT + "    def _build_tree(self):\n"
            "        def _build(manager, held=self._trigger_activity.load(self._id)):\n"
            "            return [manager]\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            ["UC._build_tree::self._trigger_activity.load"],
            id="a-builders-default-runs-before-the-run",
        ),
        pytest.param(
            _PORT_INIT + "    def _build(self, manager):\n"
            "        return self._trigger_activity.offer(manager)\n"
            "    def _build_tree(self):\n"
            "        return sender_side_bt(activity_builder=self._build)\n"
            "class Sub(UC):\n"
            "    def _prepare(self):\n"
            "        self._built = super()._build(self._m)\n",
            ["UC._build::self._trigger_activity.offer"],
            id="a-handed-method-also-called-through-super",
        ),
        pytest.param(
            _PORT_INIT + "    def _build(self, manager):\n"
            "        return self._trigger_activity.offer(manager)\n"
            "    def _build_tree(self):\n"
            "        return sender_side_bt(activity_builder=self._build)\n"
            "    def _prepare(self):\n"
            "        self._built = getattr(self, '_build')(self._m)\n",
            ["UC._build::self._trigger_activity.offer"],
            id="a-handed-method-also-called-through-getattr",
        ),
        pytest.param(
            _PORT_INIT + "    def _build(self, manager):\n"
            "        return self._trigger_activity.offer(manager)\n"
            "    def _build_tree(self):\n"
            "        return sender_side_bt(activity_builder=self._build)\n"
            "    def _prepare(self):\n"
            "        self._built = type(self)._build(self, self._m)\n",
            ["UC._build::self._trigger_activity.offer"],
            id="a-handed-method-also-called-through-its-class",
        ),
        pytest.param(
            "def _now(activity_builder):\n"
            "    return activity_builder('manager')\n"
            + _PORT_INIT
            + "    def _build_tree(self):\n"
            "        def _build(manager):\n"
            "            return self._trigger_activity.offer(manager)\n"
            "        self._built = _now(activity_builder=_build)\n"
            "        return sender_side_bt(activity_builder=_build)\n",
            ["UC._build_tree._build::self._trigger_activity.offer"],
            id="handed-to-a-helper-in-the-scan-that-runs-it-at-once",
        ),
    ],
)
def test_port_detector(source: str, expected: list[str]) -> None:
    """The trigger port is followed as a store, and only the functions the
    tree runs may call it."""
    assert [
        f"{use.function}::{use.shown}"
        for use in store_uses(_corpus.parse_inline(source), _PKG, _PORT_RULE)
    ] == expected


@pytest.mark.spec("BT-25-009")
def test_a_module_helper_another_module_calls_before_the_run_is_a_site() -> (
    None
):
    """A helper the tree runs in its own module, imported and called before
    the run in another, runs outside the tree."""
    helper = _corpus.parse_inline(
        "def _offer(trigger_activity, manager):\n"
        "    return trigger_activity.offer(manager)\n"
        + _PORT_INIT
        + "    def _build_tree(self):\n"
        "        def _build(manager):\n"
        "            return _offer(self._trigger_activity, manager)\n"
        "        return sender_side_bt(activity_builder=_build)\n"
    )
    caller = _corpus.parse_inline(
        f"from {_PKG} import _offer\n"
        + _PORT_INIT
        + "    def _prepare(self):\n"
        "        self._built = _offer(self._trigger_activity, self._m)\n"
    )
    trees = [helper, caller]
    tree_run = tree_run_functions(trees, _PORT_RULE.builders)
    assert [
        f"{use.function}::{use.shown}"
        for use in store_uses(
            helper,
            _PKG,
            _PORT_RULE,
            definitions=definitions_in(trees),
            tree_run=tree_run,
        )
    ] == ["_offer::trigger_activity.offer"]
    assert store_uses(helper, _PKG, _PORT_RULE) == []


@pytest.mark.spec("BT-25-009")
def test_the_tree_runs_what_is_nested_in_a_function_it_runs() -> None:
    """A builder's nested function and lambda are the tree's; a lambda in a
    builder's default argument runs where the builder's ``def`` does."""
    tree = _corpus.parse_inline(
        _PORT_INIT + "    def _build_tree(self):\n"
        "        def _build(manager, pick=lambda m: m):\n"
        "            def _inner():\n"
        "                return manager\n"
        "            return [_inner(), (lambda: manager)()]\n"
        "        return sender_side_bt(activity_builder=_build)\n"
    )
    run = tree_run_functions([tree], _PORT_RULE.builders)
    named = sorted(
        fn.name
        for fn in run
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    lambdas = [ast.unparse(fn) for fn in run if isinstance(fn, ast.Lambda)]
    assert named == ["_build", "_inner"]
    assert lambdas == ["lambda: manager"]
