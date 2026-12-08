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
"""Changed symbols, spec markers, and the test index.

Requirements: SR-12-002, SR-12-003, SR-12-015, SR-12-016.
"""

from __future__ import annotations

import ast
import json
import warnings
from collections.abc import Iterable, Iterator
from dataclasses import replace
from pathlib import Path, PurePosixPath

from vultron.metadata.specs import marked_tests
from vultron.metadata.specs.backstop import _model
from vultron.metadata.specs.backstop._model import (
    TestFile,
)
from vultron.metadata.specs.marked_tests import spec_call_ids
from vultron.metadata.text_cache import cached_read, code_version

_BLOCK_FIELDS = ("body", "orelse", "finalbody", "handlers", "cases")


#: Module-level boilerplate that is not part of any module's API.  ``logger``
#: is assigned in nearly every module here, so treating it as a changed symbol
#: matches every requirement that says ``logger.info`` and flags its group on
#: any diff that touches a logging line (observed: CLP-13 on a bridge change).
BOILERPLATE_SYMBOLS = frozenset({"logger", "log", "LOGGER", "LOG"})


def symbol_names(node: ast.stmt) -> list[str]:
    """The API names a top-level statement defines (dunders and loggers excluded)."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        names = [node.name]
    elif isinstance(node, ast.Assign):
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
    elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        names = [node.target.id]
    else:
        return []
    return [
        n
        for n in names
        if not (n.startswith("__") and n.endswith("__"))
        and n not in BOILERPLATE_SYMBOLS
    ]


def _span(node: ast.stmt) -> range:
    decorators = getattr(node, "decorator_list", [])
    start = min([node.lineno] + [d.lineno for d in decorators])
    return range(start, (node.end_lineno or node.lineno) + 1)


def changed_nodes(
    tree: ast.Module, lines: frozenset[int] | set[int] | None
) -> list[ast.stmt]:
    """Top-level symbol nodes whose span intersects *lines* (all if None)."""
    return [
        node
        for node in tree.body
        if symbol_names(node)
        and (lines is None or any(n in lines for n in _span(node)))
    ]


def changed_symbols(
    tree: ast.Module, lines: frozenset[int] | set[int] | None
) -> set[str]:
    """Names of the top-level symbols changed by *lines* (SR-12-002, SR-12-016)."""
    return {
        n for node in changed_nodes(tree, lines) for n in symbol_names(node)
    }


def _statements(body: Iterable[ast.AST]) -> Iterator[ast.AST]:
    """Yield statements in *body* and every nested block, expressions skipped.

    Walking statements only is several times faster than ``ast.walk`` over
    the whole test tree, and imports and markers only occur at this level.
    """
    for node in body:
        yield node
        for attr in _BLOCK_FIELDS:
            child = getattr(node, attr, None)
            if isinstance(child, list):
                yield from _statements(child)


def _marker_exprs(node: ast.AST) -> list[ast.expr]:
    """Decorators, and the value of a ``pytestmark = ...`` assignment."""
    exprs = list(getattr(node, "decorator_list", []))
    if isinstance(node, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets
    ):
        exprs.append(node.value)
    return exprs


def _call_spec_ids(expr: ast.expr) -> set[str]:
    return {
        spec_id for sub in ast.walk(expr) for spec_id in spec_call_ids(sub)
    }


def spec_ids_in(nodes: Iterable[ast.AST]) -> set[str]:
    """IDs in ``pytest.mark.spec(...)`` markers on or within *nodes*."""
    return {
        spec_id
        for node in _statements(nodes)
        for expr in _marker_exprs(node)
        for spec_id in _call_spec_ids(expr)
    }


def _is_vultron(module: str | None) -> bool:
    return module is not None and (
        module == "vultron" or module.startswith("vultron.")
    )


def _is_test_module(module: str | None) -> bool:
    return module is not None and (
        module == "test" or module.startswith("test.")
    )


def _vultron_imports(
    tree: ast.Module,
) -> tuple[set[str], set[tuple[str, str]], set[str], set[str]]:
    modules: set[str] = set()
    names: set[tuple[str, str]] = set()
    plain: set[str] = set()
    test_modules: set[str] = set()
    for node in _statements(tree.body):
        if isinstance(node, ast.Import):
            plain.update(a.name for a in node.names if _is_vultron(a.name))
            modules.update(a.name for a in node.names if _is_vultron(a.name))
            test_modules.update(
                a.name for a in node.names if _is_test_module(a.name)
            )
        elif (
            not isinstance(node, ast.ImportFrom)
            or node.level != 0
            or node.module is None
        ):
            continue
        elif _is_vultron(node.module):
            modules.add(node.module)
            for alias in node.names:
                names.add((node.module, alias.name))
                modules.add(f"{node.module}.{alias.name}")
        elif _is_test_module(node.module):
            test_modules.add(node.module)
            test_modules.update(f"{node.module}.{a.name}" for a in node.names)
    return modules, names, plain, test_modules


def index_test_file(path: str, source: str) -> TestFile | None:
    """Index one test file; ``None`` when it does not parse.

    The index of a text is kept on disk (:mod:`vultron.metadata.text_cache`),
    so a tool run over an unchanged test tree does not parse it again: every
    ``targeted-tests`` and ``pyright-changed`` run indexes the whole tree
    (#7036). The entry holds no path, so one serves the text at any path.
    """
    indexed = cached_read(
        "test-index",
        _INDEX_VERSION,
        source,
        _index_source,
        encode=_encode_index,
        decode=_decode_index,
    )
    return None if indexed is None else replace(indexed, path=path)


#: The version of the test-file reader, which keys its entries on disk.
_INDEX_VERSION = code_version(
    Path(__file__), Path(_model.__file__), Path(marked_tests.__file__)
)


def _index_source(source: str) -> TestFile | None:
    """:func:`index_test_file` of *source* at path ``""``, parsed now.

    A ``SyntaxWarning`` is ignored, so the entry kept on disk does not
    depend on the warnings filter of the process that wrote it.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source)
    except SyntaxError:
        return None
    modules, names, plain, test_modules = _vultron_imports(tree)
    return TestFile(
        "",
        frozenset(modules),
        frozenset(names),
        frozenset(spec_ids_in(tree.body)),
        frozenset(plain),
        frozenset(test_modules),
    )


def _encode_index(indexed: TestFile | None) -> str:
    if indexed is None:
        return json.dumps(None)
    return json.dumps(
        {
            "modules": sorted(indexed.modules),
            "names": sorted(indexed.names),
            "spec_ids": sorted(indexed.spec_ids),
            "plain_imports": sorted(indexed.plain_imports),
            "test_imports": sorted(indexed.test_imports),
        }
    )


def _decode_index(text: str) -> TestFile | None:
    data = json.loads(text)
    if data is None:
        return None
    return TestFile(
        "",
        frozenset(data["modules"]),
        frozenset((module, name) for module, name in data["names"]),
        frozenset(data["spec_ids"]),
        frozenset(data["plain_imports"]),
        frozenset(data["test_imports"]),
    )


def build_test_index(root: Path) -> dict[str, TestFile]:
    """Index every ``test/**/test_*.py`` file under *root*."""
    index = {}
    for file in sorted((root / "test").rglob("test_*.py")):
        rel = file.relative_to(root).as_posix()
        info = index_test_file(rel, file.read_text(encoding="utf-8"))
        if info is not None:
            index[rel] = info
    return index


def module_name(path: str) -> str:
    """Dotted module name for a repo-relative ``.py`` path."""
    parts = PurePosixPath(path).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _module_dir(path: str) -> PurePosixPath:
    """``a/b/c`` for ``vultron/a/b/c.py`` and ``vultron/a/b/c/__init__.py``."""
    rel = PurePosixPath(path).relative_to("vultron")
    return rel.parent if rel.name == "__init__.py" else rel.with_suffix("")


def mirror_tests(path: str, test_paths: Iterable[str]) -> list[str]:
    """Tests at the mirror path of a ``vultron/`` source file."""
    stem = _module_dir(path)
    if str(stem) == ".":
        return []
    flat = PurePosixPath("test") / stem.parent / f"test_{stem.name}.py"
    prefix = f"test/{stem}/"
    return sorted(
        t
        for t in test_paths
        if t == flat.as_posix()
        or (t.startswith(prefix) and "/" not in t[len(prefix) :])
    )


def owner_modules(module: str) -> set[str]:
    """*module* and its ancestor packages below ``vultron`` (re-exports)."""
    parts = module.split(".")
    return {".".join(parts[:i]) for i in range(2, len(parts) + 1)}


def imported_symbols(
    test: TestFile, module: str, symbols: set[str]
) -> set[str]:
    """Changed *symbols* that *test* imports by name from *module*."""
    owners = owner_modules(module)
    return {n for m, n in test.names if n in symbols and m in owners}
