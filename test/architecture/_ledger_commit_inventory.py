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

"""Derive, from code, the ledger ``semantic_type`` values the CASE_MANAGER commits.

Companion to ``test_ledger_semantic_types_are_replayed.py`` (RSH-08-004).  Two
paths commit an entry:

* **The receive-side commit.**  ``CommitCaseLedgerEntryNode`` records the
  received activity under its ``MessageSemantics`` value.  A received use case
  reaches it when a tree factory it calls — directly or through further
  ``vultron.core`` functions — passes ``create_receive_activity_tree`` a
  ``case_id`` that is not the literal ``None`` (CLP-10-013), or a
  ``case_lookup`` that publishes the case at run time (BT-25-009), or builds the
  commit node or guarded-commit subtree itself.  :func:`received_commit_semantics`
  follows those calls from every routed use case's methods.
* **Explicit commits.**  A node that commits an entry of its own passes
  ``semantic_type=`` to the commit tree; :func:`explicit_semantic_types` collects
  every such keyword's value (a literal, a constant, or a ``self.<CONST>``
  class constant resolved through each subclass), plus every ``*SEMANTIC_TYPE``
  constant passed as a positional call argument under ``vultron/core``.  A
  value assigned to a local first (``semantic_type = <CONST>``, then
  ``semantic_type=semantic_type``) is read from each assignment in the
  enclosing function; one threaded through a parameter is found at the call
  that supplies it; any other unresolvable value fails the scan.  A
  constant a replay slot only compares against is not a call argument, so
  defining one never makes a type look committed.

No source is read or parsed outside ``_corpus`` (TB-13-001, TB-13-003): a
function reached from a live object is placed by ``_corpus.function_place``,
and its file is parsed once into a per-file summary (:func:`_named_calls_in`).
A text-only fixed point (:func:`_names_that_may_commit`) first names every
top-level definition that could reach a commit, and the precise walk parses
only modules mentioning one of those names (TB-13-002, TB-13-008); explicit
commits are found only on the lines that mention ``semantic_type=`` or
``SEMANTIC_TYPE``. Both derivations pause the garbage collector and the
combined set is cached per process, so each ratchet test stays inside the
TB-13-004 budget.
"""

import ast
import functools
import importlib
import inspect
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from types import MappingProxyType, ModuleType
from typing import Any

from test.architecture import _corpus
from vultron.semantic_registry import use_case_map
from vultron.subclasses import all_subclasses

_RECEIVE_FACTORY = "create_receive_activity_tree"
#: Building either of these commits the received activity whatever the case id.
_COMMIT_BUILDERS = frozenset(
    {
        "CommitCaseLedgerEntryNode",
        "create_guarded_commit_case_ledger_entry_tree",
    }
)
_CORE_ROOT = _corpus.REPO_ROOT / "vultron" / "core"
_CALL_DEPTH_LIMIT = 8


def _callee_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _resolve(name: str, module: ModuleType) -> object:
    """Resolve *name* as *module* sees it, or through a module it imported."""
    found = getattr(module, name, None)
    if found is not None:
        return found
    for value in vars(module).values():
        if inspect.ismodule(value) and hasattr(value, name):
            return getattr(value, name)
    return None


@functools.cache
def _names_that_may_commit() -> frozenset[str]:
    """Top-level ``vultron.core`` names whose definition may reach a commit.

    :func:`_corpus.names_reaching` from the commit builders and the receive
    factory: a text-only fixed point that parses nothing, and whose result
    *is* the prefilter of the precise walk, which parses only a module that
    mentions one of these names (TB-13-002, TB-13-008).  It over-approximates
    — by name, not by resolution, and ignoring ``case_id=None`` — and
    :func:`_commits` decides.
    """
    return _corpus.names_reaching(
        frozenset({*_COMMIT_BUILDERS, _RECEIVE_FACTORY}), under=_CORE_ROOT
    )


def _calls_in(node: ast.AST) -> Iterator[ast.Call]:
    return (n for n in ast.walk(node) if isinstance(n, ast.Call))


#: A call by its callee's bare name, and whether it passes a ``case_id``
#: (:func:`_passes_a_case_id`): all :func:`_call_commits` reads of a call.
_NamedCall = tuple[str, bool]


@functools.cache
def _named_calls(fn: Callable[..., Any]) -> tuple[_NamedCall, ...]:
    """Every call in *fn*'s definition whose callee has a bare name.

    Empty, without parsing, unless *fn*'s module mentions a name that may
    commit (:func:`_names_that_may_commit`); otherwise read from the
    summary of *fn*'s file (:func:`_named_calls_in`), so no source is
    re-read through ``inspect`` and each file is parsed once (TB-13-001,
    TB-13-003).

    A summary, not the call nodes: the cache lives for the process, and the
    corpus keeps no tree (#6959).
    """
    fragments = (
        *_COMMIT_BUILDERS,
        _RECEIVE_FACTORY,
        *_names_that_may_commit(),
    )
    place = _corpus.function_place(fn, mentioning=fragments)
    if place is None:
        return ()
    path, line = place
    return _named_calls_in(path).get(line, ())


@functools.cache
def _named_calls_in(path: Path) -> Mapping[int, tuple[_NamedCall, ...]]:
    """:func:`_named_calls` of every definition in *path*, by start line.

    One parse per file however many of its functions the walk reaches; a
    summary, kept for the process, where the tree is not.
    """
    return MappingProxyType(
        {
            line: tuple(
                (name, _passes_a_case_id(node))
                for node in _calls_in(definition)
                if (name := _callee_name(node)) is not None
            )
            for line, definition in _corpus.definitions_by_line(path).items()
        }
    )


def _commits(fn: Callable[..., Any], seen: set[Any], depth: int = 0) -> bool:
    """True when *fn*, or a ``vultron.core`` function it calls, commits."""
    if fn in seen or depth > _CALL_DEPTH_LIMIT:
        return False
    seen.add(fn)
    calls = _named_calls(fn)
    if not calls:
        return False
    module = inspect.getmodule(fn)
    assert module is not None
    return any(_call_commits(call, module, seen, depth) for call in calls)


def _passes_a_case_id(call: ast.Call) -> bool:
    """True unless a ``create_receive_activity_tree`` call passes ``None``.

    A call passing a ``case_lookup`` commits too: the tree commits to the
    case its lookup publishes (BT-25-009).
    """
    lookup = next(
        (kw.value for kw in call.keywords if kw.arg == "case_lookup"), None
    )
    if lookup is not None and not (
        isinstance(lookup, ast.Constant) and lookup.value is None
    ):
        return True
    case_id = next(
        (kw.value for kw in call.keywords if kw.arg == "case_id"),
        call.args[1] if len(call.args) > 1 else None,
    )
    return not (isinstance(case_id, ast.Constant) and case_id.value is None)


def _call_commits(
    call: _NamedCall, module: ModuleType, seen: set[Any], depth: int
) -> bool:
    """True when *call* commits, directly or through the function it names."""
    name, passes_a_case_id = call
    if name in _COMMIT_BUILDERS:
        return True
    if name == _RECEIVE_FACTORY:
        return passes_a_case_id
    # A call through an alias (``import f as g``, ``g = f``) is in the set
    # too: the fixed point summarises each alias as a call of its original.
    if name not in _names_that_may_commit():
        return False
    target = _resolve(name, module)
    if inspect.isclass(target):
        target = getattr(target, "__init__", None)
    return (
        inspect.isfunction(target)
        and target.__module__.startswith("vultron.core")
        and _commits(target, seen, depth + 1)
    )


@_corpus.gc_paused()
def received_commit_semantics() -> set[str]:
    """``MessageSemantics`` values a received use case commits as an entry."""
    committed: set[str] = set()
    for semantic, use_case in use_case_map().items():
        seen: set[Any] = set()
        if any(
            # Inherited methods too: a shared base class may build the tree.
            _commits(member, seen)
            for _, member in inspect.getmembers(use_case, inspect.isfunction)
        ):
            committed.add(semantic.value)
    return committed


def _module_name(path: Path) -> str:
    rel = path.relative_to(_corpus.REPO_ROOT).with_suffix("")
    return ".".join(rel.parts)


#: ``semantic_type=`` values that thread a caller's value through rather than
#: name one; the scan finds the value where the caller supplies it.  Any other
#: unresolvable value fails the scan, so a new commit cannot go unclassified.
_PASS_THROUGH_SEMANTIC_TYPES = frozenset(
    {
        "semantic_type",
        "self.semantic_type",
        "self._semantic_type",
        "chain_entry.semantic_type",
    }
)

#: Pass-throughs admitted in one module only, so the generic expression does
#: not exempt a commit elsewhere (a replica re-minting a received entry would
#: write ``semantic_type=entry.semantic_type``; CLP-07-013/014).
_MODULE_PASS_THROUGH_SEMANTIC_TYPES: dict[str, frozenset[str]] = {
    # ``HashChainLedgerRecord.from_ledger_entry`` rebuilds a record from an
    # entry already committed, to check its hash; it commits nothing.
    "vultron.core.models.case_ledger.record": frozenset(
        {"entry.semantic_type"}
    ),
    # ``CommitCaseLedgerEntryNode`` records a received activity under its
    # ``MessageSemantics``; :func:`received_commit_semantics` finds each.
    "vultron.core.behaviors.case.nodes.lifecycle": frozenset(
        {"semantic_type"}
    ),
    # The CASE_MANAGER's answer to a content offer and the change an
    # admitted one makes take their types from the offer's kind;
    # :func:`_content_offer_semantic_types` reads them from the kinds table.
    "vultron.core.behaviors.case.nodes.content_offer": frozenset(
        {"self._semantic_type()", "offer.kind.change.value"}
    ),
    # The relays' nested ``commit_and_apply_decision`` commits the consent-row
    # entries ``consent_row_entry`` builds, whose two constants the scan finds
    # in ``copy_commit``; it goes with the relays' conversion (#6552).
    "vultron.core.behaviors.embargo.decided_entries": frozenset(
        {"entry.semantic_type"}
    ),
}


def _content_offer_semantic_types() -> set[str]:
    """Every type a content offer's decision commits: answers and changes.

    One table names them per kind (CM-34), so a new kind's types are
    found without a scan of the nodes that commit them.
    """
    from vultron.core.models.case_content_offer import (
        CASE_CONTENT_OFFER_KINDS,
    )

    return {
        value
        for kind in CASE_CONTENT_OFFER_KINDS.values()
        for value in (kind.accept.value, kind.reject.value, kind.change.value)
    }


def _constant_value(expr: ast.expr, module: ModuleType) -> str | None:
    """The string *expr* names: a literal, or a constant reached from *module*.

    Handles a bare name (``SEMANTIC_TYPE``) and an attribute chain rooted at a
    module-level name (``MessageSemantics.FOO.value``).
    """
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return expr.value
    chain: list[str] = []
    while isinstance(expr, ast.Attribute):
        chain.insert(0, expr.attr)
        expr = expr.value
    if not isinstance(expr, ast.Name) or expr.id == "self":
        return None
    value: Any = getattr(module, expr.id, None)
    for attr in chain:
        value = getattr(value, attr, None)
    return value if isinstance(value, str) else None


def _class_attribute_values(
    owner: ast.ClassDef, attr: str, module: ModuleType
) -> set[str]:
    """``<cls>.<attr>`` for *owner* and every subclass that overrides it."""
    cls = getattr(module, owner.name, None)
    if not inspect.isclass(cls):
        return set()
    values = {getattr(sub, attr, None) for sub in {cls} | all_subclasses(cls)}
    return {value for value in values if isinstance(value, str)}


def _calls_on_lines_with(
    path: Path, tree: ast.AST, fragment: str
) -> Iterator[ast.Call]:
    """Every call in *tree* whose source lines include *fragment*.

    Descends only into nodes whose line span holds such a line, so the bulk
    of a module — prose, unrelated classes — is never visited.
    """
    lines = {
        number
        for number, line in enumerate(
            _corpus.source_of(path).splitlines(), start=1
        )
        if fragment in line
    }
    pending: list[ast.AST] = [tree]
    while pending:
        node = pending.pop()
        start = getattr(node, "lineno", None)
        if start is not None:
            end = getattr(node, "end_lineno", None) or start
            if not any(start <= line <= end for line in lines):
                continue
            if isinstance(node, ast.Call):
                yield node
        pending.extend(ast.iter_child_nodes(node))


def _enclosing_class(tree: ast.AST, node: ast.AST) -> ast.ClassDef | None:
    """The innermost class whose source lines contain *node*, if any."""
    line = _corpus.node_line(node)
    owner: ast.ClassDef | None = None
    for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
        end = cls.end_lineno or cls.lineno
        if cls.lineno <= line <= end and (
            owner is None or cls.lineno >= owner.lineno
        ):
            owner = cls
    return owner


def _enclosing_function(
    tree: ast.AST, node: ast.AST
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """The innermost function whose source lines contain *node*, if any."""
    line = _corpus.node_line(node)
    owner: ast.FunctionDef | ast.AsyncFunctionDef | None = None
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        end = fn.end_lineno or fn.lineno
        if fn.lineno <= line <= end and (
            owner is None or fn.lineno >= owner.lineno
        ):
            owner = fn
    return owner


def _local_assignments(
    tree: ast.AST, call: ast.Call, name: str
) -> list[ast.expr]:
    """Each value assigned to the local *name* in the function holding *call*.

    A commit that picks its semantic type into a local first
    (``semantic_type = CREATE_EMBARGO_CONSENT_SEMANTIC_TYPE`` in one branch,
    another constant in the other, then ``semantic_type=semantic_type``) is
    found through those assignments.  Empty when *name* is never assigned
    there, as for a parameter, which the caller resolves instead.
    """
    fn = _enclosing_function(tree, call)
    if fn is None:
        return []
    return [
        stmt.value
        for stmt in ast.walk(fn)
        if isinstance(stmt, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == name
            for target in stmt.targets
        )
    ] + [
        stmt.value
        for stmt in ast.walk(fn)
        if isinstance(stmt, ast.AnnAssign)
        and stmt.value is not None
        and isinstance(stmt.target, ast.Name)
        and stmt.target.id == name
    ]


def _assigned_values(
    assigned: list[ast.expr], module: ModuleType, call: ast.Call, name: str
) -> Iterator[str]:
    """The constant each of *assigned* names.

    A local computed rather than named (the receive-side commit reads the
    received event's semantics) is admitted only as a pass-through of its
    own module (:data:`_MODULE_PASS_THROUGH_SEMANTIC_TYPES`), whose types the
    receive-side scan finds instead.

    Raises:
        AssertionError: on an assigned value the scan cannot resolve in a
            module that does not declare the local a pass-through, so a local
            never hides a commit.
    """
    resolved = [_constant_value(value, module) for value in assigned]
    if all(value is not None for value in resolved):
        yield from (value for value in resolved if value is not None)
        return
    assert name in _MODULE_PASS_THROUGH_SEMANTIC_TYPES.get(
        module.__name__, frozenset()
    ), (
        f"{module.__name__}:{call.lineno}: cannot resolve the local semantic"
        f" type {name}; assign it a constant, or add a pass-through whose"
        " commits the scan finds elsewhere"
    )


def _semantic_type_keyword_values(
    path: Path, tree: ast.AST, module: ModuleType
) -> Iterator[str]:
    """The value of every ``semantic_type=`` keyword in *tree*.

    ``self.<NAME>`` with an upper-case *NAME* is a class constant: it resolves
    through the enclosing class and each subclass that overrides it.

    Raises:
        AssertionError: on a value the scan cannot resolve and that is not a
            known pass-through (:data:`_PASS_THROUGH_SEMANTIC_TYPES`, or
            :data:`_MODULE_PASS_THROUGH_SEMANTIC_TYPES` for its module).
    """
    for node in _calls_on_lines_with(path, tree, "semantic_type="):
        for kw in node.keywords:
            if kw.arg != "semantic_type":
                continue
            value = _constant_value(kw.value, module)
            if value is not None:
                yield value
                continue
            expr = kw.value
            if (
                isinstance(expr, ast.Attribute)
                and isinstance(expr.value, ast.Name)
                and expr.value.id == "self"
                and expr.attr.lstrip("_").isupper()
                and (owner := _enclosing_class(tree, node)) is not None
            ):
                yield from _class_attribute_values(owner, expr.attr, module)
                continue
            if isinstance(expr, ast.Name) and (
                assigned := _local_assignments(tree, node, expr.id)
            ):
                yield from _assigned_values(assigned, module, node, expr.id)
                continue
            source = ast.unparse(expr)
            assert source in _PASS_THROUGH_SEMANTIC_TYPES or (
                source
                in _MODULE_PASS_THROUGH_SEMANTIC_TYPES.get(
                    module.__name__, frozenset()
                )
            ), (
                f"{module.__name__}:{node.lineno}: cannot resolve"
                f" semantic_type={source}; name a constant, or add a"
                " pass-through whose caller the scan resolves"
            )


def _semantic_type_positional_values(
    path: Path, tree: ast.AST, module: ModuleType
) -> Iterator[str]:
    """Each ``*SEMANTIC_TYPE`` constant passed as a positional call argument.

    A commit helper that takes the semantic type positionally
    (``_commit_one(case_id, object_id, CREATE_CASE_SEMANTIC_TYPE, ...)``) is found
    here.  A constant only *compared* against an entry's ``semantic_type`` — a
    replay slot's condition — is never a call argument, so it is not counted.
    """
    for node in _calls_on_lines_with(path, tree, "SEMANTIC_TYPE"):
        for arg in node.args:
            if isinstance(arg, ast.Name) and arg.id.endswith("SEMANTIC_TYPE"):
                value = _constant_value(arg, module)
                if value is not None:
                    yield value


@_corpus.gc_paused()
def explicit_semantic_types() -> set[str]:
    """Semantic types a ``vultron.core`` node passes to a commit of its own."""
    found: set[str] = set()
    for path, tree in _corpus.files_mentioning(
        "SEMANTIC_TYPE", under=_CORE_ROOT
    ):
        module = importlib.import_module(_module_name(path))
        found.update(_semantic_type_positional_values(path, tree, module))
    for path, tree in _corpus.files_mentioning(
        "semantic_type=", under=_CORE_ROOT
    ):
        module = importlib.import_module(_module_name(path))
        found.update(_semantic_type_keyword_values(path, tree, module))
    return found | _content_offer_semantic_types()


@functools.cache
def _committed_semantic_types() -> frozenset[str]:
    return frozenset(received_commit_semantics() | explicit_semantic_types())


def committed_semantic_types() -> set[str]:
    """Every ``semantic_type`` the code base can commit to a case ledger.

    Derived once per process: the scan reads only import-time state, and the
    ratchets that ask for it each stay inside their budget (TB-13).
    """
    return set(_committed_semantic_types())
