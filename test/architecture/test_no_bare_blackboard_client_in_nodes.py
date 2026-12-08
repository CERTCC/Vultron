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

"""Node code attaches blackboard clients to its node, never builds a bare one.

A tree run releases the clients of every node in the tree (BT-25-004,
``release_tree_clients``), and it finds them through each node's
``blackboards`` list, which only ``Behaviour.attach_blackboard_client`` fills.
A bare ``py_trees.blackboard.Client(...)`` built in node code is on no
node's list, so no run releases it, and py_trees keeps it in its
process-global registry for the life of the process (#6727).

The scan covers every module under ``vultron/``, because nodes live outside
``core/behaviors/`` too (use-case leaves, the demo fuzzer).  A site is the
function that names ``Client`` itself (a call, an alias, a ``partial``, a
subclass; never an annotation), keyed ``<path>::<qualname>``.  Only the
runners in :data:`RUNNER_CLIENT_EXEMPTIONS` may build one: each releases its
own client itself, on every outcome.

Spec: BT-25-004.
"""

import ast
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import MappingProxyType

import pytest

from test.architecture import _corpus

_VULTRON_ROOT = _corpus.REPO_ROOT / "vultron"

# A pinned exemption set, not a ratchet: the tree runners' own clients.  A
# runner is no node, so no tree run releases its client; each releases the
# client itself, in a ``finally``.
# permanent: BT-25-004
RUNNER_CLIENT_EXEMPTIONS: Mapping[str, str] = MappingProxyType(
    {
        "vultron/core/behaviors/bridge/tree_setup.py::_BridgeSetup.setup_tree": (
            "the bridge writes the run's context (datalayer, actor id) before"
            " the tree exists, and releases the client once the keys are"
            " written"
        ),
        "vultron/core/behaviors/inbox/_process_payload.py::_write_inbox_inputs": (
            "the inbox runner writes the pipeline's inputs before the tree"
            " runs, and releases the client once the keys are written"
        ),
        "vultron/core/behaviors/inbox/_process_payload.py::_read_inbox_outcome": (
            "the inbox runner reads the outcome after the tree has run and"
            " been released, and releases the client once it has read"
        ),
    }
)


def _client_names(tree: ast.AST) -> tuple[frozenset[str], frozenset[str]]:
    """The names a module binds to ``Client`` and to its module.

    Returns ``(client_names, module_names)``: the local names bound by
    ``from py_trees.blackboard import Client [as X]``, and the dotted names
    that reach ``py_trees.blackboard`` (``py_trees.blackboard`` itself, and
    any ``import ... as`` or ``from py_trees import blackboard`` alias).
    """
    clients: set[str] = set()
    modules: set[str] = {"py_trees.blackboard"}
    for node in _corpus.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            for alias in node.names:
                local = alias.asname or alias.name
                if (
                    node.module == "py_trees.blackboard"
                    and alias.name == "Client"
                ):
                    clients.add(local)
                elif node.module == "py_trees" and alias.name == "blackboard":
                    modules.add(local)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "py_trees" and alias.asname:
                    modules.add(f"{alias.asname}.blackboard")
                elif alias.name == "py_trees.blackboard" and alias.asname:
                    modules.add(alias.asname)
    return frozenset(clients), frozenset(modules)


def _dotted(expr: ast.expr) -> str | None:
    """``a.b.c`` for a chain of attribute reads on a name, else ``None``."""
    parts: list[str] = []
    while isinstance(expr, ast.Attribute):
        parts.append(expr.attr)
        expr = expr.value
    if not isinstance(expr, ast.Name):
        return None
    parts.append(expr.id)
    return ".".join(reversed(parts))


def _names_client(
    node: ast.AST, clients: frozenset[str], modules: frozenset[str]
) -> bool:
    """Whether *node* is a read of ``Client`` itself, by any name.

    A read, not only a call: ``make = Client``, ``partial(Client, ...)`` and
    ``class Mine(Client)`` each build a bare client later.
    """
    if isinstance(node, ast.Name):
        return isinstance(node.ctx, ast.Load) and node.id in clients
    if isinstance(node, ast.Attribute) and node.attr == "Client":
        owner = _dotted(node.value)
        return owner is not None and owner in modules
    return False


def _scoped_nodes(
    body: list[ast.stmt], scope: str
) -> Iterator[tuple[str, ast.AST]]:
    """Each node under *body*, outside annotations, with its scope's qualname.

    The scope is the innermost function or class; a node at module level is
    reported under *scope* itself, which is ``<module>`` at the top.  A
    decorator, a default and a base class belong to the scope around what
    they decorate.  An annotation is never reached: a function's parameter
    and return annotations are not walked, nor an ``AnnAssign``'s, because
    naming ``Client`` as a type builds nothing.
    """
    pending: list[tuple[ast.AST, str]] = [(stmt, scope) for stmt in body]
    while pending:
        node, where = pending.pop()
        if isinstance(
            node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
        ):
            inner = (
                node.name if where == "<module>" else f"{where}.{node.name}"
            )
            pending += [(stmt, inner) for stmt in node.body]
            outer: list[ast.AST] = [*node.decorator_list]
            if isinstance(node, ast.ClassDef):
                outer += [*node.bases, *(k.value for k in node.keywords)]
            else:
                defaults = (*node.args.defaults, *node.args.kw_defaults)
                outer += [d for d in defaults if d is not None]
            pending += [(n, where) for n in outer]
            continue
        yield where, node
        children = (
            [c for c in (node.target, node.value) if c is not None]
            if isinstance(node, ast.AnnAssign)
            else ast.iter_child_nodes(node)
        )
        pending += [(child, where) for child in children]


def bare_client_sites(tree: ast.AST, rel: str) -> frozenset[str]:
    """Every ``<rel>::<qualname>`` in *tree* that reads ``Client`` itself."""
    clients, modules = _client_names(tree)
    assert isinstance(tree, ast.Module)
    return frozenset(
        f"{rel}::{where}"
        for where, node in _scoped_nodes(tree.body, "<module>")
        if _names_client(node, clients, modules)
    )


def _found() -> frozenset[str]:
    found: set[str] = set()
    for path, tree in _corpus.files_mentioning("Client", under=_VULTRON_ROOT):
        rel = Path(path).relative_to(_corpus.REPO_ROOT).as_posix()
        found |= bare_client_sites(tree, rel)
    return frozenset(found)


@pytest.fixture(scope="module")
def found() -> frozenset[str]:
    return _found()


def refusal(sites: frozenset[str]) -> str:
    """The failure for *sites*: each one, and what to write instead."""
    return "\n".join(
        [
            "A bare py_trees.blackboard.Client(...) is built outside the tree"
            " runners.  No tree run releases it, so it stays in py_trees'"
            " process-global registry (BT-25-004).  Attach it to its node"
            " with self.attach_blackboard_client(...) instead:",
            *(f"  {site}" for site in sorted(sites)),
        ]
    )


@pytest.mark.spec("BT-25-004")
def test_no_node_code_builds_a_bare_blackboard_client(
    found: frozenset[str],
) -> None:
    stray = found - RUNNER_CLIENT_EXEMPTIONS.keys()
    assert not stray, refusal(stray)


def test_every_runner_exemption_still_builds_a_client(
    found: frozenset[str],
) -> None:
    """An exemption that no longer builds a client exempts nothing."""
    stale = RUNNER_CLIENT_EXEMPTIONS.keys() - found
    assert not stale, sorted(stale)


@pytest.mark.parametrize("reason", RUNNER_CLIENT_EXEMPTIONS.values())
def test_every_runner_exemption_gives_its_reason(reason: str) -> None:
    assert reason.strip()


# ---------------------------------------------------------------------------
# Detector self-tests on synthetic sources
# ---------------------------------------------------------------------------

_REL = "vultron/core/behaviors/synthetic.py"


def _sites(source: str) -> set[str]:
    return set(bare_client_sites(_corpus.parse_inline(source), _REL))


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "import py_trees\n"
            "class N(Behaviour):\n"
            "    def setup(self):\n"
            "        self._bb = py_trees.blackboard.Client(name='n')\n",
            {"N.setup"},
            id="fully-qualified",
        ),
        pytest.param(
            "from py_trees.blackboard import Client\n"
            "class N(Behaviour):\n"
            "    def __init__(self):\n"
            "        self._bb = Client(name='n')\n",
            {"N.__init__"},
            id="imported-name",
        ),
        pytest.param(
            "from py_trees.blackboard import Client as BB\n"
            "def helper():\n"
            "    return BB(name='h')\n",
            {"helper"},
            id="aliased-name",
        ),
        pytest.param(
            "from py_trees import blackboard\n"
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        blackboard.Client(name='n')\n",
            {"N.update"},
            id="imported-module",
        ),
        pytest.param(
            "import py_trees as pt\n"
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        pt.blackboard.Client(name='n')\n",
            {"N.update"},
            id="aliased-package",
        ),
        pytest.param(
            "import py_trees.blackboard as bb\n"
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        def inner():\n"
            "            return bb.Client(name='n')\n"
            "        return inner()\n",
            {"N.update.inner"},
            id="aliased-module-nested-function",
        ),
        pytest.param(
            "import py_trees\n"
            "CLIENT = py_trees.blackboard.Client(name='module')\n",
            {"<module>"},
            id="module-level",
        ),
        pytest.param(
            "import py_trees\n"
            "class N(Behaviour):\n"
            "    def setup(self):\n"
            "        make = py_trees.blackboard.Client\n"
            "        self._bb = make(name='n')\n",
            {"N.setup"},
            id="class-bound-to-a-name",
        ),
        pytest.param(
            "import functools\n"
            "from py_trees.blackboard import Client\n"
            "MAKE = functools.partial(Client, name='n')\n",
            {"<module>"},
            id="partial",
        ),
        pytest.param(
            "import py_trees\n"
            "class Mine(py_trees.blackboard.Client):\n"
            "    pass\n",
            {"<module>"},
            id="subclass",
        ),
        pytest.param(
            "import py_trees\n"
            "class N(Behaviour):\n"
            "    def setup(self, bb: py_trees.blackboard.Client = None)"
            " -> py_trees.blackboard.Client:\n"
            "        self._bb: py_trees.blackboard.Client = bb\n"
            "        return bb\n",
            set(),
            id="annotations-only",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def setup(self):\n"
            "        self._bb = self.attach_blackboard_client(name='n')\n",
            set(),
            id="attached-to-its-node",
        ),
        pytest.param(
            "import httpx\ndef fetch():\n    return httpx.Client()\n",
            set(),
            id="another-library-client",
        ),
        pytest.param(
            "from httpx import Client\ndef fetch():\n    return Client()\n",
            set(),
            id="another-library-client-by-name",
        ),
    ],
)
def test_the_scan_finds_each_client_shape(
    source: str, expected: set[str]
) -> None:
    assert _sites(source) == {f"{_REL}::{q}" for q in expected}


def test_a_bare_client_in_a_node_is_refused() -> None:
    """A synthetic node's bare client is outside the exemptions and named."""
    sites = frozenset(
        _sites(
            "import py_trees\n"
            "class LeakyNode(Behaviour):\n"
            "    def setup(self):\n"
            "        self._bb = py_trees.blackboard.Client(name='leaky')\n"
        )
    )
    stray = sites - RUNNER_CLIENT_EXEMPTIONS.keys()
    assert stray == {f"{_REL}::LeakyNode.setup"}
    message = refusal(stray)
    assert f"{_REL}::LeakyNode.setup" in message
    assert "attach_blackboard_client" in message
    assert "BT-25-004" in message


def test_a_runner_file_exempts_only_its_runner_functions() -> None:
    """A node added beside a runner is a site: exemptions name functions."""
    rel = "vultron/core/behaviors/inbox/_process_payload.py"
    sites = bare_client_sites(
        _corpus.parse_inline(
            "import py_trees\n"
            "def _read_inbox_outcome():\n"
            "    py_trees.blackboard.Client(name='result')\n"
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        py_trees.blackboard.Client(name='n')\n"
        ),
        rel,
    )
    assert sites - RUNNER_CLIENT_EXEMPTIONS.keys() == {f"{rel}::N.update"}
