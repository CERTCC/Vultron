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
"""Core treats object ids as opaque URIs (MV-05-002).

An id names an object and carries no other meaning, so code that reads
structure into it depends on how one sender mints its ids.  This scan looks
in ``vultron/core/`` for the two ways an id is taken apart: slicing it on
``/`` (``split``, ``rsplit``, ``partition``, ``rpartition``) where the value
sliced reads as an id or URI, and parsing it with ``urlparse`` or
``urlsplit``.  Each site is keyed by its file and enclosing function.

A site that reads a URI only as URI grammar allows, or builds a display
label that is never stored, compared or sent, is listed in
:data:`URI_LEVEL_READS` with its reason.  Every other site deconstructs an
id: it builds an id, a blackboard key or message text from the id's last
path segment, so two ids that share a last segment collide.  The test
that no such site remains is held as a strict xfail until they are gone.
"""

import ast
import re

import pytest

from test.architecture import _corpus

_CORE_ROOT = _corpus.REPO_ROOT / "vultron" / "core"

#: Methods that slice a string at a separator.
_SLICERS = frozenset({"split", "rsplit", "partition", "rpartition"})

#: Functions that parse a string as a URL.
_URL_PARSERS = frozenset({"urlparse", "urlsplit"})

#: A receiver expression whose source names an id or a URI.
_ID_LIKE = re.compile(r"(?i)(?<![a-z])(?:\w*_)?(?:id|ids|uri|iri)(?![a-z])")

#: Sites allowed to read into a URI, and why each is allowed: a read of URI
#: grammar, or a display label that is never stored, compared or sent.
URI_LEVEL_READS: dict[tuple[str, str], str] = {
    (
        "vultron/core/behaviors/actor_resolution_tree.py",
        "RequireDeliverablePeerNode.update",
    ): "URI validation: checks the peer id is an absolute http(s) URI",
    (
        "vultron/core/behaviors/store_scope.py",
        "same_authority",
    ): (
        "compares the authority component, which OID-01-002 makes"
        " deployment-controlled, to tell which node hosts an actor"
    ),
    (
        "vultron/core/predicates/addressing.py",
        "participants_collection_case_id",
    ): (
        "reads an address naming a case's participants collection, the"
        " form IE-11-002 defines, not an object id"
    ),
    (
        "vultron/core/display.py",
        "friendly_name",
    ): (
        "the report tool's fallback actor label, which DRPT-03-008 requires"
        " to come from the URI path segment; a label is never stored,"
        " compared or sent"
    ),
}

_HELD = (
    "MV-05-002: core builds blackboard keys from the last path segment of"
    " an id, as BTND-03-004 and BTND-03-008 prescribe. Tracked by #7054."
)


class _IdSlicingSites(ast.NodeVisitor):
    """Collect the enclosing scope of every id-slicing or URL-parsing call."""

    def __init__(self) -> None:
        self._scope: list[str] = []
        self.sites: set[str] = set()

    def _visit_scope(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    ) -> None:
        self._scope.append(node.name)
        self.generic_visit(node)
        self._scope.pop()

    visit_FunctionDef = _visit_scope
    visit_AsyncFunctionDef = _visit_scope
    visit_ClassDef = _visit_scope

    def visit_Call(self, node: ast.Call) -> None:
        if _slices_an_id_on_slash(node) or _parses_a_url(node):
            self.sites.add(".".join(self._scope) or "<module>")
        self.generic_visit(node)


def _slices_an_id_on_slash(node: ast.Call) -> bool:
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr in _SLICERS
        and bool(node.args)
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "/"
        and _ID_LIKE.search(ast.unparse(func.value)) is not None
    )


def _parses_a_url(node: ast.Call) -> bool:
    func = node.func
    name = (
        func.id
        if isinstance(func, ast.Name)
        else func.attr
        if isinstance(func, ast.Attribute)
        else None
    )
    return name in _URL_PARSERS


def _sites_in(tree: ast.AST) -> set[str]:
    finder = _IdSlicingSites()
    finder.visit(tree)
    return finder.sites


def _core_sites() -> frozenset[tuple[str, str]]:
    return frozenset(
        (path.relative_to(_corpus.REPO_ROOT).as_posix(), site)
        for path, tree in _corpus.files_mentioning(
            "split(", "partition(", *_URL_PARSERS, under=_CORE_ROOT
        )
        for site in _sites_in(tree)
    )


@pytest.mark.parametrize(
    "source",
    [
        "def f(invitee_id):\n    return invitee_id.split('/')[-1]\n",
        "def f(self):\n    return self.object_id.rsplit('/', 1)[-1]\n",
        "def f(uri):\n    return uri.rstrip('/').rsplit('/', 1)[-1]\n",
        "def f(case_id):\n    return case_id.rpartition('/')[2]\n",
        "from urllib.parse import urlparse\ndef f(peer):\n    urlparse(peer)\n",
    ],
)
def test_the_scan_sees_each_way_of_taking_an_id_apart(source: str) -> None:
    assert _sites_in(_corpus.parse_inline(source)) == {"f"}


@pytest.mark.parametrize(
    "source",
    [
        "def f(name):\n    return name.split('/')\n",
        "def f(invitee_id):\n    return invitee_id.split('|')\n",
        "def f(case_id):\n    return case_id == 'x'\n",
    ],
)
def test_the_scan_ignores_what_is_not_an_id_taken_apart(source: str) -> None:
    assert _sites_in(_corpus.parse_inline(source)) == set()


def test_every_allowed_uri_level_read_is_still_seen() -> None:
    """An allowed site the scan no longer finds means the scan went blind."""
    assert set(URI_LEVEL_READS) <= _core_sites()


@pytest.mark.xfail(strict=True, reason=_HELD)
@pytest.mark.spec("MV-05-002")
def test_core_takes_no_object_id_apart() -> None:
    deconstructions = sorted(_core_sites() - set(URI_LEVEL_READS))

    assert deconstructions == [], (
        "core code reads structure into an object id; store and compare ids"
        " as opaque strings (MV-05-002), or list a URI-grammar read in"
        f" URI_LEVEL_READS with its reason: {deconstructions}"
    )
