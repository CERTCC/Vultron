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
"""Find each place a use case reaches the store instead of handing it on.

The scan behind BT-25-009's two checks — a received use case, and a trigger
use case, reads no store outside its tree (ADR-0195, ADR-0207).  A
:class:`StoreRule` names what differs between them: the package a store may
be handed into, the runner it is handed to, and whether the bridge itself is
off limits.

A *store* here is a parameter annotated with a persistence port
(``...Persistence``, ``DataLayer``) or named ``dl`` / ``datalayer``, and any
``self`` attribute assigned one.  Each use of a store must be one of:

- the value of a ``self.<attr> = <store>`` assignment (the constructor
  keeping it);
- an argument of the rule's runner, of ``super().__init__``, or of a
  function or class defined in the rule's package (a sibling use case or a
  shared runner helper, whose own parameters the scan checks in turn).

Every other use is a :class:`StoreUse`: a method call or attribute read on
the store (``self._dl.read(...)``), or the store passed to any other
callable (a reader such as ``announced_ledger_entry(self._dl, ...)``).
"""

import ast
from collections.abc import Iterable
from dataclasses import dataclass

from test.architecture import _corpus

#: Parameter names that carry the store whatever their annotation.
_STORE_NAMES = frozenset({"dl", "datalayer"})

_Function = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda


@dataclass(frozen=True)
class StoreRule:
    """What one use-case family may do with its store.

    Attributes:
        package: The package whose callables may be handed a store; each
            one's own store parameters are checked in turn.
        runner: The one callable a store may be handed to and not checked
            further (the family's runner).
        bridge: A name no module may reference at all, or ``None``.
        init_slot: Whether the first parameter of every ``__init__`` is a
            store whatever it is called (the use-case protocol's
            ``__init__(dl, request)``).
        unchecked_methods: Store methods this rule leaves to another (a
            write, where another check owns writes).
    """

    package: str
    runner: str
    bridge: str | None = None
    init_slot: bool = False
    unchecked_methods: frozenset[str] = frozenset()


@dataclass(frozen=True)
class StoreUse:
    """One use of a store the rule forbids.

    Attributes:
        line: The line it is on.
        function: The qualified name of the function it is in (``""`` at
            module level).
        shown: The first line of the expression that uses the store.
    """

    line: int
    function: str
    shown: str


def _is_store_annotation(annotation: ast.expr | None) -> bool:
    if annotation is None:
        return False
    text = ast.unparse(annotation)
    return "Persistence" in text or "DataLayer" in text


def store_parameters(fn: _Function, rule: StoreRule) -> frozenset[str]:
    """The parameters of *fn* this scan checks as a store.

    A parameter named for the store or annotated with a store port is one,
    and so, under a rule with :attr:`StoreRule.init_slot`, is the first
    parameter of every ``__init__``.
    """
    args = fn.args
    params = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    names = {
        p.arg
        for p in params
        if p.arg in _STORE_NAMES or _is_store_annotation(p.annotation)
    }
    positional = [*args.posonlyargs, *args.args]
    if (
        rule.init_slot
        and isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and fn.name == "__init__"
        and len(positional) > 1
        and positional[0].arg == "self"
    ):
        names.add(positional[1].arg)
    return frozenset(names)


def parents_of(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    """Each node of *tree* mapped to its parent."""
    return {
        child: node
        for node in ast.walk(tree)
        for child in ast.iter_child_nodes(node)
    }


def _package_imports(
    tree: ast.AST, package: str, rule: StoreRule
) -> frozenset[str]:
    """The names *tree* imports from a module in the rule's package."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = _corpus.resolve_import(
                node.module or "", node.level, package
            )
            if module == rule.package or module.startswith(f"{rule.package}."):
                names |= {a.asname or a.name for a in node.names}
    return frozenset(names)


def _local_definitions(tree: ast.AST) -> frozenset[str]:
    """The functions and classes *tree* defines, at any depth."""
    return frozenset(
        node.name
        for node in ast.walk(tree)
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        )
    )


def _is_self_attr(node: ast.AST, attrs: frozenset[str] | None = None) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
        and (attrs is None or node.attr in attrs)
    )


def _enclosing_function(
    node: ast.AST, parents: dict[ast.AST, ast.AST]
) -> _Function | None:
    current = parents.get(node)
    while current is not None:
        if isinstance(
            current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
        ):
            return current
        current = parents.get(current)
    return None


def _qualified_name(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> str:
    """The dotted name of the classes and functions *node* is nested in."""
    names: list[str] = []
    current = parents.get(node)
    while current is not None:
        if isinstance(
            current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            names.append(current.name)
        current = parents.get(current)
    return ".".join(reversed(names))


def _store_names_in_scope(
    node: ast.AST, parents: dict[ast.AST, ast.AST], rule: StoreRule
) -> frozenset[str]:
    """The store parameters of every function *node* is nested in."""
    names: set[str] = set()
    fn = _enclosing_function(node, parents)
    while fn is not None:
        names |= store_parameters(fn, rule)
        fn = _enclosing_function(fn, parents)
    return frozenset(names)


def _self_attr_targets(node: ast.AST) -> list[ast.Attribute] | None:
    """The ``self`` attributes an assignment *node* writes, or ``None`` when
    it is no assignment or writes anything else."""
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        targets = [node.target]
    else:
        return None
    attrs = [t for t in targets if isinstance(t, ast.Attribute)]
    if len(attrs) != len(targets) or not all(_is_self_attr(t) for t in attrs):
        return None
    return attrs


def store_attributes(
    tree: ast.AST,
    rule: StoreRule,
    known: frozenset[str] = frozenset(),
) -> frozenset[str]:
    """The ``self`` attributes *tree* keeps a store in.

    One is assigned a store parameter, or another store attribute (from
    *known* or found here), so a copy of a kept store is a store too.
    """
    parents = parents_of(tree)
    attrs: set[str] = set(known)
    while True:
        before = len(attrs)
        for node in ast.walk(tree):
            targets = _self_attr_targets(node)
            value = getattr(node, "value", None)
            if targets is None or value is None:
                continue
            if (
                isinstance(value, ast.Name)
                and value.id in _store_names_in_scope(node, parents, rule)
            ) or _is_self_attr(value, frozenset(attrs)):
                attrs |= {t.attr for t in targets}
        if len(attrs) == before:
            return frozenset(attrs - known)


def corpus_store_attributes(
    trees: Iterable[ast.AST], rule: StoreRule
) -> frozenset[str]:
    """The ``self`` attributes any of *trees* keeps a store in, so a subclass
    reading a base's store attribute is checked too."""
    modules = list(trees)
    attributes: frozenset[str] = frozenset()
    while True:
        grown = attributes.union(
            *(store_attributes(tree, rule, attributes) for tree in modules)
        )
        if grown == attributes:
            return attributes
        attributes = grown


def _is_super_init(func: ast.expr) -> bool:
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "__init__"
        and isinstance(func.value, ast.Call)
        and isinstance(func.value.func, ast.Name)
        and func.value.func.id == "super"
    )


#: Each function or class in the rule's package, by name: the function, or
#: the class's ``__init__`` (``None`` when it has none) with its base names.
type Definitions = dict[
    str, list[tuple[ast.FunctionDef | ast.AsyncFunctionDef | None, list[str]]]
]


def definitions_in(trees: Iterable[ast.AST]) -> Definitions:
    """The callables a store may be handed to, from *trees*."""
    found: Definitions = {}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found.setdefault(node.name, []).append((node, []))
            elif isinstance(node, ast.ClassDef):
                init = next(
                    (
                        n
                        for n in node.body
                        if isinstance(
                            n, (ast.FunctionDef, ast.AsyncFunctionDef)
                        )
                        and n.name == "__init__"
                    ),
                    None,
                )
                bases = [
                    b.id if isinstance(b, ast.Name) else ast.unparse(b)
                    for b in node.bases
                ]
                found.setdefault(node.name, []).append((init, bases))
    return found


def _initialisers(
    name: str, definitions: Definitions, depth: int = 0
) -> list[ast.FunctionDef | ast.AsyncFunctionDef] | None:
    """The functions a call of *name* runs with its arguments, or ``None``
    when one cannot be found (a class whose ``__init__`` lies outside the
    package)."""
    candidates = definitions.get(name)
    if not candidates or depth > 8:
        return None
    found: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for fn, bases in candidates:
        if fn is not None:
            found.append(fn)
            continue
        inherited = [
            _initialisers(base.partition("[")[0], definitions, depth + 1)
            for base in bases
        ]
        resolved = [fns for fns in inherited if fns is not None]
        if not resolved:
            return None
        found.extend(resolved[0])
    return found


def _receives_a_store(
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
    position: int | None,
    keyword: str | None,
    rule: StoreRule,
) -> bool:
    """Whether *fn*'s parameter at *position* (or named *keyword*) is one
    this scan checks as a store."""
    params = [*fn.args.posonlyargs, *fn.args.args]
    if params and params[0].arg in ("self", "cls"):
        params = params[1:]
    if keyword is not None:
        name = keyword
    elif position is not None and position < len(params):
        name = params[position].arg
    else:
        return False
    return name in store_parameters(fn, rule)


def _allowed_use(
    node: ast.expr,
    parents: dict[ast.AST, ast.AST],
    allowed_callees: frozenset[str],
    definitions: Definitions,
    rule: StoreRule,
) -> bool:
    """Whether the store reference *node* is kept or handed on, not used.

    A store handed to a callable in the rule's package must land in a
    parameter this scan checks as a store, so the callee's own uses are
    checked in turn.
    """
    parent = parents.get(node)
    if (
        parent is not None
        and _self_attr_targets(parent) is not None
        and getattr(parent, "value", None) is node
    ):
        return True
    if (
        isinstance(parent, ast.Attribute)
        and parent.attr in rule.unchecked_methods
        and isinstance(parents.get(parent), ast.Call)
    ):
        return True
    call = parents.get(parent) if isinstance(parent, ast.keyword) else parent
    if not isinstance(call, ast.Call) or node is call.func:
        return False
    position = next((i for i, a in enumerate(call.args) if a is node), None)
    keyword = next((kw.arg for kw in call.keywords if kw.value is node), None)
    if position is None and keyword is None:
        return False
    func = call.func
    if _is_super_init(func):
        callees = _base_initialisers(call, parents, definitions)
    elif not isinstance(func, ast.Name):
        return False
    elif func.id == rule.runner:
        return True
    elif func.id not in allowed_callees:
        return False
    else:
        callees = _initialisers(func.id, definitions)
    return bool(callees) and all(
        _receives_a_store(fn, position, keyword, rule) for fn in callees or ()
    )


def _base_initialisers(
    call: ast.Call,
    parents: dict[ast.AST, ast.AST],
    definitions: Definitions,
) -> list[ast.FunctionDef | ast.AsyncFunctionDef] | None:
    """The ``__init__`` a ``super().__init__`` *call* runs: its class's first
    base, when that base is defined in the package; else ``None``."""
    current = parents.get(call)
    while current is not None and not isinstance(current, ast.ClassDef):
        current = parents.get(current)
    if not isinstance(current, ast.ClassDef) or not current.bases:
        return None
    first = ast.unparse(current.bases[0]).partition("[")[0]
    return _initialisers(first, definitions)


def _store_getattr(node: ast.Call, attrs: frozenset[str]) -> bool:
    """Whether *node* is ``getattr(self, "<a store attribute>", ...)``."""
    return (
        isinstance(node.func, ast.Name)
        and node.func.id == "getattr"
        and len(node.args) >= 2
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "self"
        and isinstance(node.args[1], ast.Constant)
        and node.args[1].value in attrs
    )


def _is_store_reference(
    node: ast.AST,
    parents: dict[ast.AST, ast.AST],
    attrs: frozenset[str],
    rule: StoreRule,
) -> bool:
    """Whether *node* reads a store parameter or a ``self`` store attribute."""
    if isinstance(node, ast.Name):
        return isinstance(node.ctx, ast.Load) and node.id in (
            _store_names_in_scope(node, parents, rule)
        )
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.ctx, ast.Load)
        and _is_self_attr(node, attrs)
    )


def store_uses(
    tree: ast.AST,
    package: str,
    rule: StoreRule,
    *,
    definitions: Definitions | None = None,
    known_attributes: frozenset[str] = frozenset(),
) -> list[StoreUse]:
    """Each store use or bridge reference in *tree* the rule forbids.

    *package* is the module's own package (to resolve its relative
    imports), *definitions* the callables in the rule's package (this
    module's alone by default) and *known_attributes* the ``self``
    attributes any module there keeps a store in.
    """
    parents = parents_of(tree)
    allowed = _local_definitions(tree) | _package_imports(tree, package, rule)
    attrs = store_attributes(tree, rule, known_attributes) | known_attributes
    defs = definitions if definitions is not None else definitions_in([tree])
    found: list[StoreUse] = []

    def add(node: ast.AST, shown: str) -> None:
        found.append(
            StoreUse(
                line=getattr(node, "lineno", 0),
                function=_qualified_name(node, parents),
                shown=shown,
            )
        )

    bridge = rule.bridge
    for node in ast.walk(tree):
        if bridge is not None:
            if isinstance(node, ast.alias) and bridge in (
                node.name,
                node.asname,
            ):
                add(node, f"imports {bridge}")
                continue
            if (isinstance(node, ast.Name) and node.id == bridge) or (
                isinstance(node, ast.Attribute) and node.attr == bridge
            ):
                add(node, f"names {bridge}")
                continue
        if isinstance(node, ast.Call) and _store_getattr(node, attrs):
            add(node, ast.unparse(node))
            continue
        if _is_store_reference(node, parents, attrs, rule) and not (
            _allowed_use(
                node,  # type: ignore[arg-type]
                parents,
                allowed,
                defs,
                rule,
            )
        ):
            context = parents.get(node)
            shown = ast.unparse(context if context is not None else node)
            add(node, shown.splitlines()[0])
    return sorted(found, key=lambda u: (u.line, u.shown))
