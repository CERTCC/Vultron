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
"""A received use case only builds its tree and hands it to the runner.

The rule (HP-01-044, ADR-0195, BT-25-009): no code under
``vultron/core/use_cases/received/`` calls the DataLayer, passes it to
anything but the runner, or touches ``BTBridge``.  A value only the store
holds is found by a lookup node in the tree; the runner is the one place a
received run reaches the store and the bridge.

A *store* here is a parameter annotated with a persistence port
(``...Persistence``, ``DataLayer``) or named ``dl`` / ``datalayer``, and any
``self`` attribute assigned one.  Each use of a store must be one of:

- the value of a ``self.<attr> = <store>`` assignment (the constructor
  keeping it);
- an argument of ``run_received_tree``, of ``super().__init__``, or of a
  function or class defined under ``received/`` (a sibling use case or a
  shared runner helper, whose own parameters this scan checks in turn).

Every other use is a violation: a method call or attribute read on the
store (``self._dl.read(...)``), or the store passed to any other callable
(a reader such as ``announced_ledger_entry(self._dl, ...)``).  Any
reference to ``BTBridge`` is a violation too.  The set is empty, so there
is no exemption list.  The scan is :mod:`test.architecture._store_reach`'s,
shared with the trigger-side check.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from test.architecture import _corpus
from test.architecture._store_reach import (
    Definitions,
    StoreRule,
    corpus_store_attributes,
    definitions_in,
    store_attributes,
    store_uses,
)
from test.architecture._use_case_call_graph import RECEIVED_ROOT

#: The package every allowed store-taking callee is defined in.
_RECEIVED_PACKAGE = "vultron.core.use_cases.received"

#: The runner a received use case hands its tree and store to (ADR-0195).
_RUNNER = "run_received_tree"

#: The bridge no received use case may reach (BT-17-005, ADR-0195).
_BRIDGE = "BTBridge"

#: A received use case hands its store to the runner alone, never reaches
#: the bridge, and its constructor's first parameter is the store slot.
_RULE = StoreRule(
    package=_RECEIVED_PACKAGE, runner=_RUNNER, bridge=_BRIDGE, init_slot=True
)


def store_violations(
    tree: ast.AST,
    rel: str,
    package: str,
    *,
    definitions: Definitions | None = None,
    store_attributes: frozenset[str] = frozenset(),
) -> list[str]:
    """Each store use or ``BTBridge`` reference in module *rel* the rule
    forbids, as ``rel:line: what``.

    *definitions* are the callables under ``received/`` (this module's
    alone by default) and *store_attributes* the ``self`` attributes any
    module there keeps a store in, so a subclass reading a base's store
    attribute is checked too.
    """
    return [
        f"{rel}:{use.line}: {use.shown}"
        for use in store_uses(
            tree,
            package,
            _RULE,
            definitions=definitions,
            known_attributes=store_attributes,
        )
    ]


def _received_modules() -> Iterator[tuple[Path, ast.AST]]:
    return _corpus.all_trees(RECEIVED_ROOT)


@pytest.mark.spec("HP-01-044")
@pytest.mark.spec("HP-01-045")
@pytest.mark.spec("BT-25-009")
def test_no_received_use_case_reaches_the_store_or_the_bridge() -> None:
    """Under ``received/`` the store is only kept and handed to the runner."""
    modules = list(_received_modules())
    assert modules, f"corpus drifted: no module under {RECEIVED_ROOT}"
    hands_on = [
        path
        for path, tree in modules
        if any(
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id == _RUNNER
            for n in ast.walk(tree)
        )
    ]
    assert hands_on, f"corpus drifted: nothing under received/ calls {_RUNNER}"
    kept = [path for path, tree in modules if store_attributes(tree, _RULE)]
    assert kept, "corpus drifted: no received use case keeps a store"
    definitions = definitions_in(tree for _, tree in modules)
    attributes = corpus_store_attributes((tree for _, tree in modules), _RULE)
    violations = [
        line
        for path, tree in modules
        for line in store_violations(
            tree,
            path.relative_to(_corpus.REPO_ROOT).as_posix(),
            _corpus.package_of(path),
            definitions=definitions,
            store_attributes=attributes,
        )
    ]
    assert not violations, (
        "received use cases reaching the DataLayer or BTBridge: find the"
        " value with a lookup node in the tree (BT-25-009) and read the"
        " verdict from the nodes' declarations (HP-01-045, ADR-0195):\n"
        + "\n".join(f"  {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Detector self-tests on synthetic sources
# ---------------------------------------------------------------------------

_PKG = f"{_RECEIVED_PACKAGE}.fault"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        self._dl = dl\n"
            "    def execute(self):\n"
            "        return run_received_tree(t, dl=self._dl, request=r)\n",
            [],
            id="kept-and-handed-to-the-runner",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def execute(self):\n"
            "        case = self._dl.read(self._request.case_id)\n",
            ["m.py:5: self._dl.read"],
            id="method-call-on-the-store",
        ),
        pytest.param(
            "from vultron.core.behaviors.sync.nodes.refused_entry import (\n"
            "    announced_ledger_entry,\n"
            ")\n"
            "class UC:\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        self._dl = dl\n"
            "    def execute(self):\n"
            "        return announced_ledger_entry(self._dl, 'a', 'b')\n",
            ["m.py:8: announced_ledger_entry(self._dl, 'a', 'b')"],
            id="store-passed-to-a-reader",
        ),
        pytest.param(
            "def helper(*, store: CaseOutboxPersistence):\n"
            "    return store.find_case_by_report_id('r')\n",
            ["m.py:2: store.find_case_by_report_id"],
            id="annotated-helper-parameter",
        ),
        pytest.param(
            "from vultron.core.use_cases.received._offer_reply import (\n"
            "    run_offer_reply_tree,\n"
            ")\n"
            "class Sub(Base):\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        super().__init__(dl, request)\n"
            "        self._inner = Other(dl, request)\n"
            "    def execute(self):\n"
            "        return run_offer_reply_tree(dl=self._dl, request=r)\n"
            "class Other:\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        self._dl = dl\n"
            "# the imported helper, as the corpus-wide index finds it\n"
            "def run_offer_reply_tree(*, dl: CaseOutboxPersistence, request):\n"
            "    return run_received_tree(t, dl=dl, request=request)\n"
            "class Base:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n",
            [],
            id="handed-to-super-a-sibling-and-a-received-helper",
        ),
        pytest.param(
            "class Sub(Outside):\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        super().__init__(dl, request)\n",
            ["m.py:3: super().__init__(dl, request)"],
            id="handed-to-super-of-a-base-outside-received",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "        self._s = self._dl\n"
            "    def execute(self):\n"
            "        return self._s.read('x')\n",
            ["m.py:6: self._s.read"],
            id="store-copied-to-a-second-attribute",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def execute(self):\n"
            "        return getattr(self, '_dl').read('x')\n",
            ["m.py:5: getattr(self, '_dl')"],
            id="store-read-through-getattr",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, store, request):\n"
            "        self._store = store\n"
            "    def execute(self):\n"
            "        return self._store.read('x')\n",
            ["m.py:5: self._store.read"],
            id="store-slot-under-another-name",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl: CasePersistence = dl\n"
            "    def execute(self):\n"
            "        return run_received_tree(t, dl=self._dl, request=r)\n",
            [],
            id="annotated-keep-is-allowed",
        ),
        pytest.param(
            "def _peek(thing):\n"
            "    return thing.read('x')\n"
            "class UC:\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        self._dl = dl\n"
            "    def execute(self):\n"
            "        return _peek(self._dl)\n",
            ["m.py:7: _peek(self._dl)"],
            id="store-into-an-unchecked-local-parameter",
        ),
        pytest.param(
            "class Helper:\n"
            "    def __init__(self, store: CasePersistence):\n"
            "        self._store = store\n"
            "class UC:\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        self._helper = Helper(dl)\n",
            [],
            id="store-into-a-checked-constructor-parameter",
        ),
        pytest.param(
            "class Opaque:\n"
            "    pass\n"
            "class UC:\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        self._x = Opaque(dl)\n",
            ["m.py:5: Opaque(dl)"],
            id="store-into-a-class-whose-init-is-not-found",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def execute(self):\n"
            "        store = self._dl\n",
            ["m.py:5: store = self._dl"],
            id="store-aliased",
        ),
        pytest.param(
            "from vultron.core.behaviors.bridge import BTBridge\n"
            "class UC:\n"
            "    def execute(self):\n"
            "        return BTBridge(datalayer=x).execute_with_setup(t)\n",
            ["m.py:1: imports BTBridge", "m.py:4: names BTBridge"],
            id="bridge",
        ),
        pytest.param(
            "class UC:\n"
            "    def execute(self):\n"
            "        def build(actor):\n"
            "            return make_tree(self._dl)\n"
            "        return run_received_tree(build, dl=self._dl)\n"
            "    def __init__(self, dl):\n"
            "        self._dl = dl\n",
            ["m.py:4: make_tree(self._dl)"],
            id="store-read-in-a-builder",
        ),
    ],
)
def test_detector(source: str, expected: list[str]) -> None:
    assert (
        store_violations(_corpus.parse_inline(source), "m.py", _PKG)
        == expected
    )


@pytest.mark.spec("HP-01-044")
def test_a_store_attribute_kept_by_a_base_is_checked_in_a_subclass() -> None:
    """A subclass in another module reads the store its base kept."""
    sub = _corpus.parse_inline(
        "class Sub(Base):\n"
        "    def execute(self):\n"
        "        return self._dl.read('x')\n"
    )
    assert store_violations(
        sub, "m.py", _PKG, store_attributes=frozenset({"_dl"})
    ) == ["m.py:3: self._dl.read"]
