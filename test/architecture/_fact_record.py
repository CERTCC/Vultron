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

"""A compact per-file fact record of the ratchet corpus, built once per run.

Most ratchets ask a narrow question of a file: what it imports, which names
it calls, which classes it defines and on what bases, how a definition is
decorated, which string literals it holds.  A parsed tree answers each one
at about 250 KiB per file held, and every xdist worker parsed for itself
(#6959).  The record keeps only those answers, about 15 MiB for all of
``vultron/`` and ``test/`` once loaded.  One process builds it per run, in
the run's shared directory (``test/support/run_directory.py``), and every
worker reads the same file.

**The fields** come from a survey of what the tree-reading ratchets match
(#6959): calls (``ast.Call``, often through ``callee_name``) and imports
(``ast.Import``/``ast.ImportFrom``, or ``import_sites``) most, then class
definitions and their bases, string constants, and decorator lists.  So a
:class:`FileFacts` holds:

- ``imports``: every name :func:`_corpus.imported_modules` finds;
- ``calls``: every name :func:`_corpus.callee_name` gives a call;
- ``classes``: each class with its line, bases and decorators;
- ``decorated``: each decorated function with its line and decorators;
- ``strings``: every string literal that is not a docstring.

A name is a callee's or decorator's trailing name (``m.f()`` gives ``f``),
and a base is each of :func:`_corpus.trailing_names`.  Imports, calls and
strings carry no line: a line per site cost twice the memory, and a ratchet
that reports a site parses the few files the record names.

**One build per run.**  The first process to ask takes an exclusive lock on
the run directory, builds the record unless another process has, and writes
it through a temporary file and an atomic rename, so a reader never sees a
partial record.  The record is the one file left in the directory.  It lives
only for the run: pytest prunes old run directories.  Outside a pytest
session the record is built in memory and nothing is written.

Building parses every file once, one tree at a time, and holds no text; its
cost is stated in ``notes/architecture-ratchet-corpus.md``.

Spec: ``specs/testability.yaml`` TB-13-011 through TB-13-013.
"""

import ast
import fcntl
import functools
import json
import os
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

from test.architecture import _corpus
from test.support import run_directory

#: The record's file name in the run directory.
RECORD_NAME = "ratchet-fact-record.json"


class ClassFacts(NamedTuple):
    """One class definition: its name, line, base names and decorators."""

    name: str
    line: int
    bases: tuple[str, ...]
    decorators: tuple[str, ...]


class DecoratedFacts(NamedTuple):
    """One decorated function definition: its name, line and decorators.

    *line* is the ``def`` line, as ``ast.FunctionDef.lineno`` gives it.
    """

    name: str
    line: int
    decorators: tuple[str, ...]


class FileFacts(NamedTuple):
    """What the ratchets ask of one corpus file (module docstring)."""

    imports: tuple[str, ...]
    calls: tuple[str, ...]
    classes: tuple[ClassFacts, ...]
    decorated: tuple[DecoratedFacts, ...]
    strings: tuple[str, ...]


def _decorator_names(
    node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
) -> tuple[str, ...]:
    """The trailing names of *node*'s decorators, called or not, sorted."""
    names = set()
    for decorator in node.decorator_list:
        target = (
            decorator.func if isinstance(decorator, ast.Call) else decorator
        )
        name = _corpus.callee_name(target)
        if name is not None:
            names.add(name)
    return tuple(sorted(names))


def _docstring(node: ast.AST) -> ast.Constant | None:
    """The docstring constant of a module, class or function *node*."""
    body = getattr(node, "body", None)
    if not isinstance(body, list) or not body:
        return None
    first = body[0]
    if (
        isinstance(first, ast.Expr)
        and isinstance(first.value, ast.Constant)
        and isinstance(first.value.value, str)
    ):
        return first.value
    return None


_DOCSTRING_HOLDERS = (
    ast.Module,
    ast.ClassDef,
    ast.FunctionDef,
    ast.AsyncFunctionDef,
)


#: Node types that hold no fact and are the most common: about half the
#: corpus's nodes.  Tested by type, which costs less than the chain of
#: ``isinstance`` tests below.
_SKIPPED = frozenset({ast.Name, ast.Load, ast.Store, ast.Attribute, ast.arg})


def _definition_facts(
    node: ast.AST,
    classes: list[ClassFacts],
    decorated: list[DecoratedFacts],
) -> None:
    """Record *node* in *classes* or *decorated*, if it is a fact of either."""
    if isinstance(node, ast.ClassDef):
        bases = {
            name
            for base in node.bases
            for name in _corpus.trailing_names(base)
        }
        classes.append(
            ClassFacts(
                node.name,
                node.lineno,
                tuple(sorted(bases)),
                _decorator_names(node),
            )
        )
    elif (
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.decorator_list
    ):
        decorated.append(
            DecoratedFacts(node.name, node.lineno, _decorator_names(node))
        )


def _call_facts(
    node: ast.Call, package: str, calls: set[str], imports: set[str]
) -> None:
    """Record the name *node* calls, and the module it imports by name."""
    called = _corpus.callee_name(node.func)
    if called is not None:
        calls.add(called)
    if node.args or node.keywords:
        imports.update(_corpus.node_import_names(node, package))


def facts_of_tree(tree: ast.AST, package: str) -> FileFacts:
    """The record's facts for one parsed module in *package*.

    One pass over the tree (:func:`_corpus.walk`).  A docstring is seen
    with its holder, so it is known before the walk reaches the constant.
    """
    imports: set[str] = set()
    calls: set[str] = set()
    strings: set[str] = set()
    docstrings: set[int] = set()
    classes: list[ClassFacts] = []
    decorated: list[DecoratedFacts] = []
    for node in _corpus.walk(tree):
        if type(node) in _SKIPPED:
            continue
        if isinstance(node, ast.Call):
            _call_facts(node, package, calls, imports)
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, str) and id(node) not in docstrings:
                strings.add(node.value)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.update(_corpus.node_import_names(node, package))
        elif isinstance(node, _DOCSTRING_HOLDERS):
            docstring = _docstring(node)
            if docstring is not None:
                docstrings.add(id(docstring))
            _definition_facts(node, classes, decorated)
    return FileFacts(
        tuple(sorted(imports)),
        tuple(sorted(calls)),
        tuple(sorted(classes)),
        tuple(sorted(decorated)),
        tuple(sorted(strings)),
    )


def build(roots: Iterable[Path]) -> dict[Path, FileFacts]:
    """The facts of every corpus file under *roots* that parses.

    One tree at a time, none kept, with the collector paused for the burst
    of allocation (:func:`_corpus.gc_paused`).  A file that does not read or
    parse is left out, as every tree query leaves it out.
    """
    record: dict[Path, FileFacts] = {}
    with _corpus.gc_paused():
        for root in roots:
            for path in _corpus.paths_under(root):
                tree = _corpus.parse_once(path)
                if tree is not None:
                    record[path] = facts_of_tree(
                        tree, _corpus.package_of(path)
                    )
    return record


def _encode(roots: Sequence[Path], record: Mapping[Path, FileFacts]) -> str:
    """*record* of *roots* as compact JSON, keyed by absolute path."""
    return json.dumps(
        {
            "roots": [str(root) for root in roots],
            "files": {str(path): facts for path, facts in record.items()},
        },
        separators=(",", ":"),
    )


def _decode(text: str, roots: Sequence[Path]) -> dict[Path, FileFacts]:
    """The record of *roots* :func:`_encode` wrote, each repeated name held
    once.

    JSON gives every occurrence of a name its own string; sharing one
    object per distinct value halves the loaded record.  A record of other
    roots is refused: one run directory holds one record, so answering from
    it would answer for files the caller did not ask about.
    """
    stored = json.loads(text)
    if stored["roots"] != [str(root) for root in roots]:
        raise ValueError(
            f"the record holds roots {stored['roots']}, not {list(roots)}"
        )
    shared: dict[str, str] = {}

    def one(value: str) -> str:
        return shared.setdefault(value, value)

    def names(values: list[str]) -> tuple[str, ...]:
        return tuple(map(one, values))

    record: dict[Path, FileFacts] = {}
    for path, (imports, calls, classes, decorated, strings) in stored[
        "files"
    ].items():
        record[Path(path)] = FileFacts(
            names(imports),
            names(calls),
            tuple(
                ClassFacts(one(name), line, names(bases), names(decos))
                for name, line, bases, decos in classes
            ),
            tuple(
                DecoratedFacts(one(name), line, names(decos))
                for name, line, decos in decorated
            ),
            names(strings),
        )
    return record


def _remove_stale_partials(directory: Path) -> None:
    """Delete partial records a killed builder left in *directory*.

    Called under the lock, so no live builder is writing one: a partial
    file found here belongs to a process that died mid-build (killed, or
    out of memory), and its lock went with it.
    """
    for stale in directory.glob(f".{RECORD_NAME}.*.partial"):
        stale.unlink(missing_ok=True)


def ensure_record(directory: Path, roots: Sequence[Path]) -> bool:
    """Build the record of *roots* in *directory* unless it is there.

    ``True`` when this call built it.  The lock is an ``flock`` on the
    directory itself, so the record stays the directory's one file; it is
    released when the descriptor closes, also if the build raises or the
    process dies.  A partial file a dead builder left is removed before the
    next build, so no crash leaves a second file for the run.
    """
    target = directory / RECORD_NAME
    if target.exists():
        return False
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        if target.exists():
            return False
        _remove_stale_partials(directory)
        partial = directory / f".{RECORD_NAME}.{os.getpid()}.partial"
        try:
            partial.write_text(_encode(roots, build(roots)), encoding="utf-8")
            os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)
        return True
    finally:
        os.close(descriptor)


def load_record(
    directory: Path | None, roots: Sequence[Path]
) -> dict[Path, FileFacts]:
    """The record of *roots*: read from *directory*, built there first if
    absent, or built in memory when *directory* is ``None``.

    ``ValueError`` when *directory* already holds a record of other roots.
    """
    if directory is None:
        return build(roots)
    ensure_record(directory, roots)
    text = (directory / RECORD_NAME).read_text(encoding="utf-8")
    return _decode(text, roots)


@functools.cache
def _record_for(directory: Path | None) -> Mapping[Path, FileFacts]:
    """The corpus record for one run directory, loaded once per process."""
    return load_record(directory, _corpus.SCAN_ROOTS)


def fact_record() -> Mapping[Path, FileFacts]:
    """The current run's record of ``vultron/`` and ``test/``."""
    return _record_for(run_directory.shared_run_directory())


def facts_of(path: Path) -> FileFacts:
    """The facts of corpus file *path* (``KeyError`` if it does not parse)."""
    return fact_record()[path]


def facts_under(under: Path) -> Iterator[tuple[Path, FileFacts]]:
    """``(path, facts)`` for each recorded file at or below *under*, sorted."""
    record = fact_record()
    for path in _corpus.paths_under(under):
        facts = record.get(path)
        if facts is not None:
            yield path, facts
