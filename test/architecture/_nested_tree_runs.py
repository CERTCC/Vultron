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
"""The call-graph walk behind the nested-tree-run ratchet (BT-25-001).

Starts at every ``update()`` and ``tick()`` a class under
``vultron/core/behaviors/`` defines or inherits from an indexed base, and
follows each call through ``vultron/core/`` with the resolution
:class:`~test.architecture._use_case_call_graph._UseCaseCorpus` already does
for the use-case ratchets (its docstring lists the call shapes followed).
Two differences from that walk:

- **The whole body is the step.**  A nested function or a lambda a reached
  function defines is walked as part of it, called or not, so a run inside
  a callback the function hands elsewhere is still its own.  Its calls are
  credited to the enclosing function, which is where the site is named.
- **Three run shapes, not one.**  A call is a run when it is a call of the
  bridge or the received-tree runner by name, whatever its receiver
  (``execute_with_setup``, ``setup_tree``, ``execute_tree``,
  ``run_received_tree``), a construction of ``BehaviourTree`` (bare,
  ``py_trees.trees.BehaviourTree``, or an alias the module imports it as),
  or ``.tick()``/``.tick_once()``/``.tick_tock()`` on anything but the
  node's own children (:class:`_OwnChildren`).  Resolution stops at a run:
  the bridge's own methods are never entered.

A **site** is every function or method on a path from a root to a run: the
root ``update()`` itself, each helper it reaches that reaches a run, and the
function that writes the run.  Each is named
``<path>::<Class>.<method>`` or ``<path>::<function>``, after the definition
(an inherited method is one site whatever class inherits it), so a helper
two nodes share is one site, and each caller is a site of its own.

Loose readings, each with its direction:

- *Misses*: a call the walk does not resolve (an instance held on an
  attribute, ``ClassName.method()``, a base outside ``vultron/core/``) is
  not followed, so a run behind it is not seen from the node.
  :meth:`NestedRunCorpus.run_writers` lists every function that writes a
  run, reached or not, and the ratchet counts an unreached one as a site
  unless it is a runner of the act's own tree, so a run behind such a call
  is listed rather than hidden.
- *Invents*: a tick receiver is own only when it is proven own: ``self``
  only when it is the method's first parameter and never rebound, a name
  only when every binding of it in the function is a plain assignment or
  ``for`` over own children (any other binding, such as a parameter of the
  function or of one nested in it, unpacking, ``:=``, an annotated or
  augmented assignment, ``with``/``except ... as``, a ``match`` capture,
  an import, a nested ``def`` or ``global``, leaves it unproven), and a
  ``@property`` only when every ``return`` of it is own.  An own child
  reached any other way, such as ``for i, c in enumerate(self.children)``,
  is reported, never assumed.  A runner name is a run on any receiver, so
  an unrelated method named ``setup_tree`` would be reported too.  Neither
  is reported today.
- *Misses*: a runner called under another name (an alias of
  ``execute_with_setup``, a ``functools.partial``) is not a run by name; the
  call is still followed when it resolves to a definition in the index.

No ``ast.parse`` or ``rglob`` here (TB-13-003).
"""

import ast
from collections.abc import Iterator, Mapping
from pathlib import Path

from test.architecture import _corpus
from test.architecture._use_case_call_graph import (
    _FunctionDef,
    _Step,
    _UseCaseCorpus,
)

CORE_ROOT = _corpus.REPO_ROOT / "vultron" / "core"
BEHAVIORS_ROOT = CORE_ROOT / "behaviors"
USE_CASES_ROOT = CORE_ROOT / "use_cases"

#: The methods a walk starts from: a leaf's ``update()`` and a composite's
#: or decorator's ``tick()``.
ROOT_METHODS = ("update", "tick")

#: The tick methods that run a behaviour.
_TICK_METHODS = frozenset({"tick", "tick_once", "tick_tock"})

#: Calls that run a tree whatever their receiver: the bridge's entry point
#: and its two steps, and the received-tree runner.
_RUNNER_CALLEES = frozenset(
    {"execute_with_setup", "setup_tree", "execute_tree", "run_received_tree"}
)

#: The attributes of ``self`` that hold a behaviour's own children.
_OWN_CHILD_ATTRS = frozenset({"children", "decorated"})


#: A site's reasons: each run it writes and each site it calls.
Sites = dict[str, set[str]]


def _run_kind(
    call: ast.Call, owns: _OwnChildren, tree_names: frozenset[str]
) -> str | None:
    """The run *call* is, or ``None``: see the module docstring.

    *tree_names* are the names the module binds ``BehaviourTree`` to,
    aliases included.
    """
    func = call.func
    name = (
        func.attr
        if isinstance(func, ast.Attribute)
        else func.id
        if isinstance(func, ast.Name)
        else None
    )
    if name in _RUNNER_CALLEES:
        return f"{name}()"
    if name == "BehaviourTree" or (
        isinstance(func, ast.Name) and func.id in tree_names
    ):
        return "BehaviourTree()"
    if (
        isinstance(func, ast.Attribute)
        and func.attr in _TICK_METHODS
        and not owns(func.value)
    ):
        return f"{ast.unparse(func.value)}.{func.attr}()"
    return None


#: A binding the walk does not trace to its value: never own.
_UNTRACED: ast.expr = ast.Constant(value=None)


def _traced_bindings(
    func: ast.AST,
) -> Iterator[tuple[ast.Name, ast.expr]]:
    """Each plain-name assignment or ``for`` target in *func*, with its value."""
    for node in ast.walk(func):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    yield target, node.value
        elif isinstance(
            node, (ast.For, ast.AsyncFor, ast.comprehension)
        ) and isinstance(node.target, ast.Name):
            yield node.target, node.iter


def _capture_name(node: ast.AST) -> str | None:
    """The name an ``except ... as`` or a ``match`` pattern captures."""
    if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        return node.name
    if isinstance(node, ast.MatchMapping):
        return node.rest
    return None


def _untraced_names(node: ast.AST, func: ast.AST) -> list[str]:
    """The names *node* binds in a way :func:`_traced_bindings` does not."""
    if isinstance(node, ast.Name):
        return [node.id] if isinstance(node.ctx, ast.Store) else []
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [] if node is func else [node.name]
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [a.asname or a.name.split(".")[0] for a in node.names]
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return list(node.names)
    captured = _capture_name(node)
    return [] if captured is None else [captured]


class _OwnChildren:
    """Whether a tick receiver is the node's own child (or ``super()``).

    Own: a bare ``super()``; ``self.children``/``self.decorated``,
    subscripted or not, while ``self`` is the method's first parameter and
    never rebound; a name every binding of which in the function is a plain
    assignment or ``for`` target over one of those; and ``self.<p>`` where
    ``p`` is a ``@property`` of ``self``'s class whose every ``return`` is
    own.
    """

    def __init__(
        self, corpus: NestedRunCorpus, step: _Step, depth: int = 0
    ) -> None:
        self._corpus = corpus
        self._step = step
        self._depth = depth
        self._bound: dict[str, list[ast.expr]] | None = None

    @property
    def _bindings(self) -> dict[str, list[ast.expr]]:
        """What each name the function binds is bound to, read once.

        A plain assignment or a ``for`` target over a plain name binds its
        value; every other binding (:func:`_untraced_names`) binds
        :data:`_UNTRACED`, so the name is never proven own.
        """
        if self._bound is None:
            self._bound = {}
            func = self._step[2]
            traced: set[int] = set()
            for target, value in _traced_bindings(func):
                traced.add(id(target))
                self._bind(target.id, value)
            for node in ast.walk(func):
                if id(node) in traced:
                    continue
                for name in _untraced_names(node, func):
                    self._bind(name, _UNTRACED)
        return self._bound

    @property
    def _self_is_own(self) -> bool:
        """Whether ``self`` is the method's first parameter, never rebound."""
        args = self._step[2].args
        positional = [*args.posonlyargs, *args.args]
        return (
            bool(positional)
            and positional[0].arg == "self"
            and len(self._bindings.get("self", [])) == 1
        )

    def _bind(self, name: str, value: ast.expr) -> None:
        assert self._bound is not None
        self._bound.setdefault(name, []).append(value)

    def __call__(
        self, expr: ast.expr, _seen: frozenset[str] = frozenset()
    ) -> bool:
        if isinstance(expr, ast.Subscript):
            return self(expr.value, _seen)
        if isinstance(expr, ast.Call):
            return (
                isinstance(expr.func, ast.Name)
                and expr.func.id == "super"
                and not expr.args
                and not expr.keywords
            )
        if isinstance(expr, ast.Name):
            if expr.id in _seen or expr.id not in self._bindings:
                return False
            seen = _seen | {expr.id}
            return all(self(v, seen) for v in self._bindings[expr.id])
        if isinstance(expr, ast.Attribute) and (
            isinstance(expr.value, ast.Name)
            and expr.value.id == "self"
            and self._self_is_own
        ):
            if expr.attr in _OWN_CHILD_ATTRS:
                return True
            return self._own_property(expr.attr)
        return False

    def _own_property(self, attr: str) -> bool:
        if self._depth > 3:
            return False
        prop = self._corpus.property_step(self._step, attr)
        if prop is None:
            return False
        returns = [
            node.value
            for node in ast.walk(prop[2])
            if isinstance(node, ast.Return) and node.value is not None
        ]
        nested = _OwnChildren(self._corpus, prop, self._depth + 1)
        return bool(returns) and all(nested(value) for value in returns)


def _is_property(func: _FunctionDef) -> bool:
    return any(
        isinstance(d, ast.Name) and d.id == "property"
        for d in func.decorator_list
    )


class NestedRunCorpus(_UseCaseCorpus):
    """The use-case walk, re-rooted at BT nodes and widened to ``core/``."""

    # -- what a step calls -------------------------------------------------

    def step_calls(
        self, step: _Step
    ) -> Iterator[tuple[ast.Call, str | None, _Step | None]]:
        """Each call in *step*'s whole body: the run it is, or its callee."""
        module, self_type, func, _ = step
        owns = _OwnChildren(self, step)
        tree_names = frozenset(
            local
            for local, (_, name) in self._modules[
                module
            ].imported_names.items()
            if name == "BehaviourTree"
        )
        for node in ast.walk(func):
            if not isinstance(node, ast.Call):
                continue
            kind = _run_kind(node, owns, tree_names)
            if kind is not None:
                yield node, kind, None
                continue
            target = node.func
            if isinstance(target, ast.Attribute) and _is_super(target):
                yield node, None, self._resolve_super(step, target.attr)
            else:
                yield node, None, self._resolve(module, self_type, target)

    def property_step(self, step: _Step, attr: str) -> _Step | None:
        """``self.<attr>`` as a ``@property`` of *step*'s ``self``, or ``None``."""
        found = self._resolve_self(step[1], attr)
        if found is None or not _is_property(found[2]):
            return None
        return found

    # -- naming ------------------------------------------------------------

    def site_name(self, step: _Step) -> str:
        """``<path>::<qualname>`` of the definition *step* walks."""
        key = step[3]
        module, cls, name = key[0], key[1], key[2]
        assert isinstance(module, str)
        assert isinstance(name, str)
        path = self._paths[module].relative_to(_corpus.REPO_ROOT).as_posix()
        qualname = f"{cls}.{name}" if isinstance(cls, str) else name
        return f"{path}::{qualname}"

    # -- roots -------------------------------------------------------------

    def node_roots(self, under: Path) -> Iterator[_Step]:
        """The ``update()``/``tick()`` step of every class under *under*."""
        for module, _ in self.modules_under(under):
            for cls in self._modules[module].methods:
                self_type = (module, cls)
                for name in ROOT_METHODS:
                    found = self._lookup_method(self_type, name)
                    if found is not None:
                        yield self._method_step(self_type, name, found)

    # -- the walk ----------------------------------------------------------

    def nested_run_sites(self, under: Path) -> tuple[Sites, frozenset[str]]:
        """Every site on a path from a node root under *under* to a run.

        Returns the sites, each with what it reaches, and every definition
        the walk entered, run or not (so a test can show a root was seen).
        """
        steps: dict[object, _Step] = {}
        edges: dict[object, set[object]] = {}
        runs: dict[object, set[str]] = {}
        pending = list(self.node_roots(under))
        while pending:
            step = pending.pop()
            key = step[3]
            if key in steps:
                continue
            steps[key] = step
            edges[key] = set()
            runs[key] = set()
            for call, kind, callee in self.step_calls(step):
                if kind is not None:
                    runs[key].add(f"{kind} at line {call.lineno}")
                elif callee is not None:
                    edges[key].add(callee[3])
                    pending.append(callee)
        reaching = {key for key, found in runs.items() if found}
        changed = True
        while changed:
            changed = False
            for key, callees in edges.items():
                if key not in reaching and callees & reaching:
                    reaching.add(key)
                    changed = True
        sites: Sites = {}
        for key in reaching:
            site = self.site_name(steps[key])
            callees = {self.site_name(steps[c]) for c in edges[key] & reaching}
            sites.setdefault(site, set()).update(
                runs[key], (f"calls {c}" for c in callees - {site})
            )
        entered = frozenset(self.site_name(s) for s in steps.values())
        return sites, entered

    def run_writers(self, under: Path) -> Sites:
        """Every function or method under *under* that writes a run itself.

        Read without a root: a top-level function and each method of a
        top-level class, with ``self`` unbound, so ``tick`` on its own
        children reads as it does from a root.
        """
        writers: Sites = {}
        for module, _ in self.modules_under(under):
            index = self._modules[module]
            for name in index.functions:
                step = self._function_step(module, name)
                self._add_runs(writers, step)
            for cls, methods in index.methods.items():
                self_type = (module, cls)
                for name, func in methods.items():
                    step = self._method_step(
                        self_type, name, (module, cls, func)
                    )
                    self._add_runs(writers, step)
        return writers

    def _add_runs(self, writers: Sites, step: _Step) -> None:
        found = {
            f"{kind} at line {call.lineno}"
            for call, kind, _ in self.step_calls(step)
            if kind is not None
        }
        if found:
            writers.setdefault(self.site_name(step), set()).update(found)


def _is_super(func: ast.Attribute) -> bool:
    return (
        isinstance(func.value, ast.Call)
        and isinstance(func.value.func, ast.Name)
        and func.value.func.id == "super"
    )


def build_nested_run_corpus() -> NestedRunCorpus:
    """Index every module of ``vultron/core/`` except the use cases.

    A node never imports a use case (``test_behaviors_no_use_case_imports``),
    so the use cases add nothing a node's walk could reach.  ``all_trees``,
    not a prefilter: a helper chain can pass through a module that never
    spells a run itself (TB-13-002).
    """
    return NestedRunCorpus(
        {
            path: tree
            for path, tree in _corpus.all_trees(under=CORE_ROOT)
            if not path.is_relative_to(USE_CASES_ROOT)
        },
        roots={CORE_ROOT: "vultron.core"},
    )


def synthetic_corpus(files: Mapping[str, str]) -> NestedRunCorpus:
    """A corpus of *files*: paths relative to ``vultron/core/`` → source."""
    return NestedRunCorpus(
        {
            CORE_ROOT / rel: _corpus.parse_inline(src)
            for rel, src in files.items()
        },
        roots={CORE_ROOT: "vultron.core"},
    )
