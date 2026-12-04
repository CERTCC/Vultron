"""Map each source module to the test files that import it (PAD-18-002)."""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import TypeGuard

from vultron.metadata.specs.backstop import (
    SOURCE_PREFIX,
    TEST_PREFIX,
    FileChange,
    TestFile,
    build_test_index,
    changed_nodes,
    changed_symbols,
    imported_symbols,
    index_test_file,
    mirror_tests,
    module_name,
    owner_modules,
    symbol_names,
)


def _is_test_file(path: str) -> bool:
    return PurePosixPath(path).name.startswith("test_") and path.endswith(
        ".py"
    )


def _parse(source: str | None) -> ast.Module | None:
    try:
        return ast.parse(source or "")
    except SyntaxError:
        return None


def _no_history(path: str) -> str | None:
    return None


def _imports_whole_module(test: TestFile, module: str) -> bool:
    """Whether *test* reaches every name of *module*, not just some.

    ``import vultron.a.mod``, ``from vultron.a import mod`` and
    ``from vultron import a`` all reach a change to ``vultron.a.mod`` by
    attribute access, which no imported name records; a star import from
    the module or a re-exporting package binds names no import lists.
    ``vultron`` itself is not a package that counts (:func:`owner_modules`).
    """
    owners = owner_modules(module)
    for owner in owners:
        parent, _, leaf = owner.rpartition(".")
        if (parent, leaf) in test.names or owner in test.plain_imports:
            return True
    return any(name == "*" and m in owners for m, name in test.names)


def _imports_anything_from(test: TestFile, module: str, package: bool) -> bool:
    """Whether *test* imports any name from *module* or a re-exporting package.

    For a *package* (an ``__init__.py``), importing any submodule counts
    too: importing ``vultron.a.sub`` executes ``vultron/a/__init__.py``.
    """
    owners = owner_modules(module)
    return (
        _imports_whole_module(test, module)
        or any(m in owners for m, _ in test.names)
        or (package and any(m.startswith(f"{module}.") for m in test.modules))
    )


def _module_level_change(
    tree: ast.Module, lines: Iterable[int] | None
) -> bool:
    """Whether *lines* touch a top-level statement that defines no symbol.

    An import, a re-export, a registration call or an ``if TYPE_CHECKING:``
    block can break or change every importer of the module, not just the
    importers of one name. The module docstring is not such a statement.
    """
    if lines is None:
        return True
    symbols = {id(n) for n in changed_nodes(tree, None)}
    spans = [
        range(node.lineno, (node.end_lineno or node.lineno) + 1)
        for i, node in enumerate(tree.body)
        if id(node) not in symbols and not (i == 0 and _is_docstring(node))
    ]
    return any(n in span for n in lines for span in spans)


def _is_docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _top_level(tree: ast.Module) -> tuple[dict[str, str], list[str]]:
    """Each top-level symbol's AST, and the statements that define none."""
    symbols: dict[str, str] = {}
    statements: list[str] = []
    for i, node in enumerate(tree.body):
        names = symbol_names(node)
        for name in names:
            symbols[name] = ast.dump(node)
        if not names and not (i == 0 and _is_docstring(node)):
            statements.append(ast.dump(node))
    return symbols, statements


def _rewritten(old: ast.Module, new: ast.Module) -> tuple[set[str], bool]:
    """Symbols added, removed or rewritten, and whether module code changed.

    A ``-U0`` hunk names only new-side lines, so a deleted function, a
    renamed one's old name, or a removed import line leaves no changed line
    inside any symbol. Comparing the two trees catches them.
    """
    old_symbols, old_statements = _top_level(old)
    new_symbols, new_statements = _top_level(new)
    changed = {
        name
        for name in old_symbols.keys() | new_symbols.keys()
        if old_symbols.get(name) != new_symbols.get(name)
    }
    return changed, old_statements != new_statements


def importers(
    change: FileChange,
    tests: dict[str, TestFile],
    old_source: str | None = None,
) -> list[str]:
    """Test files that import a symbol *change* touched (PAD-18-002).

    A test that imports the module object is selected for any change to it.
    A change outside every top-level symbol (an import line, a re-export),
    a whole-file change (new or deleted module), or a module that no longer
    parses selects every test importing anything from it. *old_source*, the
    file at the merge base, adds the symbols the diff removed or renamed.
    """
    module = module_name(change.path)
    package = PurePosixPath(change.path).name == "__init__.py"
    tree = _parse(change.source)
    module_level = tree is None or _module_level_change(tree, change.lines)
    symbols: set[str] = set()
    old = None if old_source is None else _parse(old_source)
    if tree is not None:
        symbols = changed_symbols(tree, change.lines)
        if old is not None:
            rewritten, statements_changed = _rewritten(old, tree)
            symbols |= rewritten
            module_level = module_level or statements_changed
    if module_level:
        return sorted(
            p
            for p, t in tests.items()
            if _imports_anything_from(t, module, package)
        )
    return sorted(
        path
        for path, test in tests.items()
        if imported_symbols(test, module, symbols)
        or _imports_whole_module(test, module)
    )


def _test_side_importers(path: str, tests: dict[str, TestFile]) -> list[str]:
    """Test files that import the test-side module at *path*."""
    module = module_name(path)
    return sorted(p for p, t in tests.items() if module in t.test_imports)


def _tests_for(
    change: FileChange,
    tests: dict[str, TestFile],
    exists: Callable[[str], bool],
    old_source: Callable[[str], str | None],
) -> list[str]:
    if change.path.startswith(TEST_PREFIX):
        # A changed test file is selected explicitly: no ``vultron`` symbol
        # changed, and the mirror lookup maps only ``vultron/`` paths. So are
        # the test files importing it (a helper, or another test module).
        keep = _is_test_file(change.path) and exists(change.path)
        own = [change.path] if keep else []
        return own + _test_side_importers(change.path, tests)
    if change.path.startswith(SOURCE_PREFIX):
        return importers(
            change, tests, old_source(change.path)
        ) + mirror_tests(change.path, tests)
    return []


def _widen(
    test: TestFile, helpers: dict[str, TestFile], seen: set[str]
) -> TestFile:
    """*test* with the imports of every test-side module it reaches folded in."""
    modules, names = set(test.modules), set(test.names)
    plain, reached = set(test.plain_imports), set(test.test_imports)
    pending = [m for m in test.test_imports if m in helpers]
    while pending:
        module = pending.pop()
        if module in seen:
            continue
        seen.add(module)
        helper = helpers[module]
        modules |= helper.modules
        names |= helper.names
        plain |= helper.plain_imports
        reached |= helper.test_imports
        pending += [m for m in helper.test_imports if m in helpers]
    return replace(
        test,
        modules=frozenset(modules),
        names=frozenset(names),
        plain_imports=frozenset(plain),
        test_imports=frozenset(reached),
    )


def widen_index(
    tests: dict[str, TestFile], helpers: dict[str, TestFile]
) -> dict[str, TestFile]:
    """Fold each test's test-side imports, transitively, into its entry.

    *helpers* maps a dotted module name (``test.support.ledger``) to the
    index entry of that module, test file or not. A test that reaches
    ``vultron`` only through a helper then counts as importing what the
    helper imports, and its ``test_imports`` lists every test-side module it
    reaches, so a changed helper or test module selects it.
    """
    return {p: _widen(t, helpers, set()) for p, t in tests.items()}


#: The repository's marker for an import kept only to re-export its name.
_REEXPORT_MARKER = re.compile(r"[#]\s*noqa:[^#]*\bF401\b")


@dataclass(frozen=True)
class ModuleExports:
    """What one ``vultron`` module binds at its top level, by origin (#6222).

    Only top-level statements count: an import inside a function, an
    ``if`` or a ``try`` block, or one made by ``importlib``, binds no name a
    reader of the module text can see.
    """

    #: Names the module defines itself (a ``def``, ``class`` or assignment).
    defined: frozenset[str] = frozenset()
    #: Each name a ``from vultron... import`` (or ``import vultron.x as y``)
    #: binds, mapped to the ``(module, name)`` it comes from.
    named: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: The ``vultron`` modules the module star-imports.
    stars: tuple[str, ...] = ()
    #: The names in :attr:`named` the module declares re-exports: listed in
    #: ``__all__``, imported as themselves (``import f as f``), or with an
    #: import line that suppresses ruff's unused-import check (F401).
    declared: frozenset[str] = frozenset()
    #: The module's ``__all__``, which limits what a star import of it binds,
    #: or ``None`` when it has none.
    all_names: frozenset[str] | None = None

    def star_binds(self, name: str) -> bool:
        """Whether ``from <this module> import *`` can bind *name*."""
        if self.all_names is not None:
            return name in self.all_names
        return not name.startswith("_")


def _absolute(module: str, package: bool, node: ast.ImportFrom) -> str | None:
    """The absolute module an ``ImportFrom`` in *module* names."""
    if node.level == 0:
        return node.module
    parts = module.split(".")
    keep = len(parts) - node.level + (1 if package else 0)
    if keep <= 0:
        return None
    base = ".".join(parts[:keep])
    return f"{base}.{node.module}" if node.module else base


def _all_names(tree: ast.Module) -> frozenset[str] | None:
    """The string constants assigned to a top-level ``__all__``, if any."""
    found: set[str] | None = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
        else:
            continue
        if not any(
            isinstance(t, ast.Name) and t.id == "__all__" for t in targets
        ):
            continue
        value = node.value
        if isinstance(value, (ast.List, ast.Tuple)):
            found = found or set()
            found.update(
                e.value
                for e in value.elts
                if isinstance(e, ast.Constant) and isinstance(e.value, str)
            )
    return None if found is None else frozenset(found)


def module_exports(
    module: str, source: str, package: bool = False
) -> ModuleExports | None:
    """Read what *module* re-exports from its *source*; ``None`` if unparseable.

    *package* says *source* is an ``__init__.py``, which changes how a
    relative import resolves.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    lines = source.splitlines()
    all_names = _all_names(tree)
    defined: set[str] = set()
    named: dict[str, tuple[str, str]] = {}
    stars: list[str] = []
    declared: set[str] = set()
    for node in tree.body:
        defined.update(symbol_names(node))
        if isinstance(node, ast.Import):
            for alias, bound, origin in _module_aliases(node):
                named[bound] = origin
                if _declares(alias, _marked(lines, node, alias), all_names):
                    declared.add(bound)
            continue
        source_module = (
            _absolute(module, package, node)
            if isinstance(node, ast.ImportFrom)
            else None
        )
        if not isinstance(node, ast.ImportFrom) or not _is_vultron_module(
            source_module
        ):
            continue
        for alias in node.names:
            if alias.name == "*":
                stars.append(source_module)
                continue
            bound = alias.asname or alias.name
            named[bound] = (source_module, alias.name)
            if _declares(alias, _marked(lines, node, alias), all_names):
                declared.add(bound)
    return ModuleExports(
        frozenset(defined),
        named,
        tuple(stars),
        frozenset(declared),
        all_names,
    )


def _module_aliases(
    node: ast.Import,
) -> list[tuple[ast.alias, str, tuple[str, str]]]:
    """``import vultron.a.b as c`` binds ``c`` to ``("vultron.a", "b")``."""
    aliases: list[tuple[ast.alias, str, tuple[str, str]]] = []
    for alias in node.names:
        parent, _, leaf = alias.name.rpartition(".")
        if alias.asname and _is_vultron_module(parent):
            aliases.append((alias, alias.asname, (parent, leaf)))
    return aliases


def _marked(lines: list[str], node: ast.stmt, alias: ast.alias) -> bool:
    """Whether a ``# noqa: F401`` covers *alias* of the import *node*.

    Ruff reads the marker on the statement's first line, where it covers
    every name, and on the alias's own line in a parenthesized import.
    """
    return any(
        _REEXPORT_MARKER.search(lines[n - 1])
        for n in {node.lineno, alias.lineno}
    )


def _declares(
    alias: ast.alias, marked: bool, all_names: frozenset[str] | None
) -> bool:
    """Whether an import of *alias* declares a re-export."""
    bound = alias.asname or alias.name
    return (
        marked
        or alias.asname == alias.name
        or (all_names is not None and bound in all_names)
    )


def _is_vultron_module(module: str | None) -> TypeGuard[str]:
    """Whether *module* is ``vultron`` or a module below it."""
    return module is not None and (
        module == "vultron" or module.startswith("vultron.")
    )


def module_reader(root: Path) -> Callable[[str], ModuleExports | None]:
    """A cached reader of the ``vultron`` modules under *root*.

    It answers ``None`` for a name that is no module there (a function
    imported by name, a missing file, a module that does not parse).
    """
    cache: dict[str, ModuleExports | None] = {}

    def read(module: str) -> ModuleExports | None:
        if module not in cache:
            cache[module] = _read(root, module)
        return cache[module]

    return read


def _read(root: Path, module: str) -> ModuleExports | None:
    if not _is_vultron_module(module):
        return None
    base = root.joinpath(*module.split("."))
    for file, package in (
        (base.with_suffix(".py"), False),
        (base / "__init__.py", True),
    ):
        if file.is_file():
            return module_exports(
                module, file.read_text(encoding="utf-8"), package
            )
    return None


def _star_sources(
    module: str,
    name: str,
    exports: Callable[[str], ModuleExports | None],
    seen: set[str],
) -> list[str]:
    """The star-imported modules of *module* that can bind *name*."""
    found = exports(module)
    if found is None or module in seen:
        return []
    seen.add(module)
    sources: list[str] = []
    for star in found.stars:
        source = exports(star)
        if source is None or not source.star_binds(name):
            continue
        if (
            name in source.defined
            or name in source.named
            or _star_sources(star, name, exports, seen)
        ):
            sources.append(star)
    return sources


def _reached(
    item: tuple[str, str], exports: Callable[[str], ModuleExports | None]
) -> list[tuple[str, str]]:
    """What one import *item* re-exports, one step on.

    ``(module, "*")`` is the whole module: every star import of it and every
    re-export it declares. ``(module, name)`` is that name: its own import,
    or the star imports that can bind it, unless the module defines it.
    A name that is itself a module is the whole of that module.
    """
    module, name = item
    if name != "*" and exports(f"{module}.{name}") is not None:
        return [(f"{module}.{name}", "*")]
    found = exports(module)
    if found is None:
        return []
    if name == "*":
        return [(star, "*") for star in found.stars] + [
            found.named[n] for n in sorted(found.declared)
        ]
    if name in found.named:
        return [found.named[name]]
    if name in found.defined:
        return []
    return [(s, name) for s in _star_sources(module, name, exports, set())]


def _with_reexports(
    test: TestFile, exports: Callable[[str], ModuleExports | None]
) -> TestFile:
    pending = [*test.names, *((m, "*") for m in test.plain_imports)]
    seen = set(pending)
    added: set[tuple[str, str]] = set()
    while pending:
        for reached in _reached(pending.pop(), exports):
            if reached not in seen:
                seen.add(reached)
                added.add(reached)
                pending.append(reached)
    if not added:
        return test
    modules = {m for m, _ in added} | {
        f"{m}.{n}" for m, n in added if n != "*"
    }
    return replace(
        test,
        modules=test.modules | modules,
        names=test.names | added,
    )


def follow_reexports(
    tests: dict[str, TestFile],
    exports: Callable[[str], ModuleExports | None],
) -> dict[str, TestFile]:
    """Fold into each test what the modules it imports re-export (#6222).

    A test importing a module whole (``import m``, ``from pkg import m``,
    ``from m import *``) also imports, whole, every module ``m`` star-imports,
    and each name ``m`` declares a re-export (:class:`ModuleExports`). A
    test importing a name from ``m`` also imports that name from where ``m``
    got it. Both are followed transitively. *exports* reads one module
    (:func:`module_reader`).

    A module's other imports are not followed: a test of ``m`` is not
    selected for a change to a function ``m`` calls (ADR-0126).
    """
    return {p: _with_reexports(t, exports) for p, t in tests.items()}


def build_index(
    root: Path, paths: Iterable[str] | None = None
) -> dict[str, TestFile]:
    """The test index with test-side imports (:func:`widen_index`) and
    re-exports (:func:`follow_reexports`) followed.

    With *paths*, only those test files are indexed, and only the test-side
    modules they reach are read: the same entries the whole index holds for
    them, at the cost of the files they touch instead of the whole tree.
    """
    if paths is None:
        tests = build_test_index(root)
        helpers = _all_helpers(root, tests)
    else:
        tests = {
            path: indexed
            for path in paths
            if (indexed := _index_path(root, path)) is not None
        }
        helpers = _reached_helpers(root, tests)
    return follow_reexports(widen_index(tests, helpers), module_reader(root))


def _index_path(root: Path, path: str) -> TestFile | None:
    return index_test_file(path, (root / path).read_text(encoding="utf-8"))


def _all_helpers(
    root: Path, tests: dict[str, TestFile]
) -> dict[str, TestFile]:
    """Every module under ``test/``, by dotted name."""
    helpers = {module_name(p): t for p, t in tests.items()}
    for file in sorted((root / TEST_PREFIX).rglob("*.py")):
        rel = file.relative_to(root).as_posix()
        if rel in tests:
            continue
        indexed = _index_path(root, rel)
        if indexed is not None:
            helpers[module_name(rel)] = indexed
    return helpers


def _reached_helpers(
    root: Path, tests: dict[str, TestFile]
) -> dict[str, TestFile]:
    """The modules under ``test/`` that *tests* reach, transitively."""
    helpers = {module_name(p): t for p, t in tests.items()}
    pending = [m for t in tests.values() for m in t.test_imports]
    while pending:
        module = pending.pop()
        if module in helpers:
            continue
        stem = PurePosixPath(*module.split("."))
        for rel in (f"{stem}.py", f"{stem}/__init__.py"):
            if (root / rel).is_file():
                indexed = _index_path(root, rel)
                if indexed is not None:
                    helpers[module] = indexed
                    pending += indexed.test_imports
                break
    return helpers
