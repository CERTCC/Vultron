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

The scan behind BT-25-009's checks that a received or trigger use case reads
no store outside its tree (ADR-0195, ADR-0207); a :class:`StoreRule` names
what differs between them.  A *store* is a parameter annotated with a
persistence port or named ``dl`` / ``datalayer``, and any ``self`` attribute
assigned one.  A use may keep it (``self.<attr> = <store>``) or hand it to
the rule's runner, ``super().__init__``, or a callable defined in the rule's
package, whose parameters are checked in turn.  Every other use — a call or
attribute read on the store, or the store passed to any other callable — is
a :class:`StoreUse`, unless it only asks whether the store is there
(``<store> is None``), which reads nothing.

A rule may name another port as its store (:attr:`StoreRule.names`,
:attr:`StoreRule.annotations`), such as the trigger port, whose loader and
builders read and write through the adapter's own store.  Such a port is
also called from the builders a use case hands its tree: under
:attr:`StoreRule.builders` a use inside one of those (see
:func:`tree_run_functions`) is the tree's, never a site.
"""

import ast
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from test.architecture import _corpus

#: Parameter names that carry the store whatever their annotation.
_STORE_NAMES = frozenset({"dl", "datalayer"})

#: Annotation substrings that mark a parameter as the store.
_STORE_ANNOTATIONS = ("Persistence", "DataLayer")

#: Decorators whose method body runs on attribute access, never as a
#: callable handed on.
_ACCESSORS = frozenset({"property", "cached_property"})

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
        names: Parameter names that carry the store whatever their
            annotation.
        annotations: Substrings of an annotation that mark its parameter
            as the store.
        builders: The keyword arguments a use case hands its tree a builder
            through (``activity_builder``): a use inside a function the tree
            runs (:func:`tree_run_functions`) is the tree's own, and so no
            site.  Empty, every use outside a node counts.
    """

    package: str
    runner: str
    bridge: str | None = None
    init_slot: bool = False
    names: frozenset[str] = _STORE_NAMES
    annotations: tuple[str, ...] = _STORE_ANNOTATIONS
    builders: frozenset[str] = frozenset()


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


def _is_store_annotation(annotation: ast.expr | None, rule: StoreRule) -> bool:
    if annotation is None:
        return False
    text = ast.unparse(annotation)
    return any(marker in text for marker in rule.annotations)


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
        if p.arg in rule.names or _is_store_annotation(p.annotation, rule)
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
    """The dotted name of the classes and functions *node* runs in.

    A function's decorators and default arguments run where its ``def``
    does (:func:`_runs_in`), so that function is not named.
    """
    names: list[str] = []
    path: list[ast.AST] = [node]
    current = parents.get(node)
    while current is not None:
        if isinstance(current, ast.ClassDef) or (
            isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef))
            and _evaluated_at_def(current).isdisjoint(path)
        ):
            names.append(current.name)
        if isinstance(
            current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
        ):
            path = []
        path.append(current)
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
    *known* or found here), so a copy of a kept store is a store too.  A
    property that returns one is one as well.
    """
    parents = parents_of(tree)
    attrs: set[str] = set(known)
    while True:
        before = len(attrs)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Return)
                and node.value is not None
                and _is_store_reference(
                    node.value, parents, frozenset(attrs), rule
                )
                and (accessor := _accessor_of(node, parents)) is not None
            ):
                attrs.add(accessor.name)
                continue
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


def _accessor_of(
    node: ast.AST, parents: dict[ast.AST, ast.AST]
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """The property *node* sits directly in, or ``None``."""
    fn = _enclosing_function(node, parents)
    if (
        isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and _is_method(fn, parents)
        and _is_accessor(fn)
    ):
        return fn
    return None


def _is_method(fn: _Function, parents: dict[ast.AST, ast.AST]) -> bool:
    return isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
        isinstance(parents.get(fn), ast.ClassDef)
    )


def _is_accessor(fn: _Function) -> bool:
    """Whether *fn* is a method whose body runs on attribute access."""
    return isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
        ast.unparse(d).rpartition(".")[2] in _ACCESSORS
        for d in fn.decorator_list
    )


def _evaluated_at_def(fn: _Function) -> frozenset[ast.AST]:
    """The parts of *fn* evaluated where its ``def`` (or ``lambda``) runs,
    not when it is called: its decorators and default arguments."""
    args = fn.args
    parts: list[ast.AST] = [
        *args.defaults,
        *(d for d in args.kw_defaults if d is not None),
    ]
    if not isinstance(fn, ast.Lambda):
        parts += fn.decorator_list
    return frozenset(parts)


def _runs_in(
    node: ast.AST, parents: dict[ast.AST, ast.AST]
) -> _Function | None:
    """The function a call of which runs *node*, or ``None`` at module level.

    That is the innermost function *node* sits in, except that a function's
    decorators and default arguments run where its ``def`` statement does,
    so in the function around it.
    """
    path: list[ast.AST] = [node]
    current = parents.get(node)
    while current is not None:
        if isinstance(
            current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
        ):
            if _evaluated_at_def(current).isdisjoint(path):
                return current
            path = []
        path.append(current)
        current = parents.get(current)
    return None


def _inside(
    node: ast.AST,
    parents: dict[ast.AST, ast.AST],
    runs: Callable[[_Function], bool],
) -> bool:
    """Whether *node* is, or runs in, a function *runs* accepts, or in one
    nested in such a function."""
    fn = (
        node
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
        )
        else _runs_in(node, parents)
    )
    while fn is not None:
        if runs(fn):
            return True
        fn = _runs_in(fn, parents)
    return False


type _Parents = dict[ast.AST, ast.AST]

#: A name's reference, with the parents of the module it is in.
type _Reference = tuple[ast.AST, _Parents]


def _imported_as(tree: ast.AST, name: str) -> frozenset[str]:
    """The local names *tree* imports a function called *name* under."""
    return frozenset(
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.name == name
    )


def _getattr_name(node: ast.AST) -> str | None:
    """The attribute name ``getattr(<object>, "<name>", ...)`` looks up."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "getattr"
        and len(node.args) >= 2
        and isinstance(node.args[1], ast.Constant)
        and isinstance(node.args[1].value, str)
    ):
        return node.args[1].value
    return None


type _ByName = dict[str, list[ast.AST]]


def _named_functions(
    modules: list[tuple[ast.AST, _Parents]],
) -> tuple[_ByName, _ByName, dict[ast.AST, list[_Reference]]]:
    """The methods and module-level functions of *modules* by name, and
    each named function with the bare-name references in its own scope."""
    methods: _ByName = {}
    module_level: _ByName = {}
    found: dict[ast.AST, list[_Reference]] = {}
    for tree, parents in modules:
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            found[fn] = []
            if _is_method(fn, parents):
                methods.setdefault(fn.name, []).append(fn)
                continue
            scope = _enclosing_function(fn, parents)
            if scope is None:
                module_level.setdefault(fn.name, []).append(fn)
                scope = tree
            found[fn] = [
                (name, parents)
                for name in ast.walk(scope)
                if isinstance(name, ast.Name)
                and isinstance(name.ctx, ast.Load)
                and name.id == fn.name
            ]
    return methods, module_level, found


def _referenced(
    node: ast.AST,
    methods: _ByName,
    module_level: _ByName,
    imported: dict[str, str],
) -> list[ast.AST]:
    """The methods and module-level functions *node* refers to by name."""
    if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
        return [*methods.get(node.attr, []), *module_level.get(node.attr, [])]
    if (looked_up := _getattr_name(node)) is not None:
        return methods.get(looked_up, [])
    if (
        isinstance(node, ast.Name)
        and isinstance(node.ctx, ast.Load)
        and node.id in imported
    ):
        return module_level[imported[node.id]]
    return []


def _references(
    modules: list[tuple[ast.AST, _Parents]],
) -> dict[ast.AST, list[_Reference]]:
    """Each named function of *modules*, with every reference to its name.

    A method is referenced through any object (``self.<name>``,
    ``super().<name>``, ``type(self).<name>``, ``<Class>.<name>``) or by
    ``getattr(<object>, "<name>")`` in any module.  A module-level function
    is referenced by its bare name in its own module, by the name another
    module imports it under, and as ``<module>.<name>`` anywhere.  A nested
    function is referenced by its bare name in the function it is nested
    in.  A name two functions share is a reference to both, which can only
    make a function count as run outside the tree.
    """
    methods, module_level, found = _named_functions(modules)
    for tree, parents in modules:
        imported = {
            local: name
            for name in module_level
            for local in _imported_as(tree, name)
        }
        for node in parents:
            for fn in _referenced(node, methods, module_level, imported):
                found[fn].append((node, parents))
    return found


def tree_run_functions(
    trees: Iterable[ast.AST], builders: frozenset[str]
) -> frozenset[ast.AST]:
    """The functions of *trees* a use case hands its tree, never runs itself.

    A builder a node calls, such as the activity builder a trigger hands
    ``sender_side_bt``, runs inside the tree, so what it reads and writes is
    the tree's.  A function is handed on when it is the value of a keyword
    argument named in *builders* (``activity_builder=_build``) of a call to
    a function the scanned modules do not define: one they define may call
    the builder at once.  The tree runs a function nested in one it runs,
    and a function every reference to which (:func:`_references`) hands it
    on or calls it from a function the tree runs; a lambda only when it is
    handed on itself.  Any other reference — a call in ``_prepare``, a
    ``key=`` or ``map`` argument, a lambda called on the spot, a
    ``super()`` or ``getattr`` call — runs it outside the tree, and so do a
    property, a function nothing names (``execute``) and a template hook the
    base calls itself (``_prepare``, ``_build_tree``).  A function's
    decorators and default arguments run where its ``def`` does
    (:func:`_runs_in`).  A call cycle hands nothing on.
    """
    modules = [(tree, parents_of(tree)) for tree in trees]
    references = _references(modules)
    parents_of_fn = {
        fn: parents
        for tree, parents in modules
        for fn in ast.walk(tree)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
    }
    defined = frozenset(
        fn.name
        for fn in parents_of_fn
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    verdicts: dict[ast.AST, bool] = {}

    def to_the_scan(func: ast.expr) -> bool:
        """Whether *func* names a function the scanned modules define."""
        return (isinstance(func, ast.Name) and func.id in defined) or (
            isinstance(func, ast.Attribute) and func.attr in defined
        )

    def handed_on(node: ast.AST, parents: _Parents) -> bool:
        keyword = parents.get(node)
        call = parents.get(keyword) if keyword is not None else None
        return (
            isinstance(keyword, ast.keyword)
            and keyword.value is node
            and keyword.arg in builders
            and isinstance(call, ast.Call)
            and not to_the_scan(call.func)
        )

    def runs(fn: _Function) -> bool:
        if fn in verdicts:
            return verdicts[fn]
        verdicts[fn] = False  # a call cycle hands nothing on
        parents = parents_of_fn[fn]
        outer = _runs_in(fn, parents)
        if outer is not None and runs(outer):
            verdict = True
        elif isinstance(fn, ast.Lambda):
            verdict = handed_on(fn, parents)
        elif _is_accessor(fn):
            verdict = False
        else:
            refs = references.get(fn, [])
            verdict = bool(refs) and all(
                handed_on(ref, ref_parents)
                or (
                    isinstance(call := ref_parents.get(ref), ast.Call)
                    and call.func is ref
                    and _inside(call, ref_parents, runs)
                )
                for ref, ref_parents in refs
            )
        verdicts[fn] = verdict
        return verdict

    return frozenset(fn for fn in parents_of_fn if runs(fn))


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


def _is_presence_check(compare: ast.Compare, node: ast.expr) -> bool:
    """Whether *compare* only asks whether *node* is there (``is None``)."""
    operands = [compare.left, *compare.comparators]
    return all(
        isinstance(op, (ast.Is, ast.IsNot)) for op in compare.ops
    ) and all(
        operand is node
        or (isinstance(operand, ast.Constant) and operand.value is None)
        for operand in operands
    )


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
    if isinstance(parent, ast.Compare) and _is_presence_check(parent, node):
        return True
    if isinstance(parent, ast.Return) and _accessor_of(parent, parents):
        # A property handing out the store is a store attribute itself, so
        # each of its uses is checked instead (store_attributes).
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
    tree_run: frozenset[ast.AST] | None = None,
) -> list[StoreUse]:
    """Each store use or bridge reference in *tree* the rule forbids.

    *package* is the module's own package (to resolve its relative
    imports), *definitions* the callables in the rule's package (this
    module's alone by default), *known_attributes* the ``self``
    attributes any module there keeps a store in, and *tree_run* the
    functions there the tree runs (:func:`tree_run_functions`, of this
    module alone by default), read only under :attr:`StoreRule.builders`.
    """
    parents = parents_of(tree)
    in_tree: frozenset[ast.AST] = (
        (
            tree_run
            if tree_run is not None
            else tree_run_functions([tree], rule.builders)
        )
        if rule.builders
        else frozenset()
    )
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
        if in_tree and _inside(node, parents, in_tree.__contains__):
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
