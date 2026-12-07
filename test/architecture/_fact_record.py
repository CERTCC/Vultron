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

**At collection, in parallel.**  A one-process build takes more than
TB-13-004's 10 s tier, so it runs at collection: when a ratchet module
reads the record while it is imported (a ``parametrize`` value), or else in
the root ``conftest.py``'s ``pytest_collection_finish`` when a selected
test's module reaches this one (:func:`any_uses_record`,
:func:`ensure_run_record`).  The run's other workers wait on the lock with
nothing else to do, so every on-disk build deals its files out to spawned
child processes (:func:`build_processes`); each child parses
every file of its share once, one tree at a time, and holds no text.  The
cost is stated in ``notes/architecture-ratchet-corpus.md``.

**The questions** a ratchet asks of the record are the functions at the end
of this module: who imports a module (:func:`relative_importers`,
:func:`importers_where`), who calls a name (:func:`callers_of`), and which
files meet a condition and so need a parse (:func:`chosen`,
:func:`trees_where`).  :func:`facts_of_source` gives a control its sample.

Spec: ``specs/testability.yaml`` TB-13-011 through TB-13-016.
"""

import ast
import fcntl
import functools
import json
import multiprocessing
import os
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

from test.architecture import _corpus
from test.support import run_directory, xdist_workers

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


#: Below this many files a build runs in its own process: starting a child
#: interpreter costs more than parsing a few hundred files.
PARALLEL_FLOOR = 500


def _facts_of_paths(paths: Sequence[Path]) -> dict[Path, FileFacts]:
    """The facts of each of *paths* that parses, one tree at a time.

    None is kept, with the collector paused for the burst of allocation
    (:func:`_corpus.gc_paused`).  A file that does not read or parse is
    left out, as every tree query leaves it out.  The unit of work a build
    hands each child process.
    """
    record: dict[Path, FileFacts] = {}
    with _corpus.gc_paused():
        for path in paths:
            tree = _corpus.parse_once(path)
            if tree is not None:
                record[path] = facts_of_tree(tree, _corpus.package_of(path))
    return record


def build(
    roots: Iterable[Path], *, processes: int = 1
) -> dict[Path, FileFacts]:
    """The facts of every corpus file under *roots* that parses, in
    listing order.

    With *processes* above one and at least :data:`PARALLEL_FLOOR` files,
    the files are dealt out to that many child interpreters, started fresh
    (``spawn``): a fork would copy a test worker's threads and its imported
    ``vultron``.  The caller sizes *processes* (:func:`build_processes`).
    """
    paths = [path for root in roots for path in _corpus.paths_under(root)]
    if processes <= 1 or len(paths) < PARALLEL_FLOOR:
        return _facts_of_paths(paths)
    chunks = [paths[start::processes] for start in range(processes)]
    with ProcessPoolExecutor(
        max_workers=processes,
        mp_context=multiprocessing.get_context("spawn"),
    ) as pool:
        parts = list(pool.map(_facts_of_paths, chunks))
    found = {path: facts for part in parts for path, facts in part.items()}
    return {path: found[path] for path in paths if path in found}


def build_processes() -> int:
    """How many child processes the run's one build uses.

    The build runs at collection (:func:`ensure_run_record`), while the
    run's other workers wait on its lock, so their share of the container
    is idle.  It takes the child budget one test may use
    (:func:`xdist_workers.child_process_budget`), which is sized from the
    cgroup, never from ``os.cpu_count()``.
    """
    return xdist_workers.child_process_budget()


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


def ensure_record(
    directory: Path, roots: Sequence[Path], *, processes: int = 1
) -> bool:
    """Build the record of *roots* in *directory* unless it is there.

    ``True`` when this call built it.  The lock is an ``flock`` on the
    directory itself, so the record stays the directory's one file; it is
    released when the descriptor closes, also if the build raises or the
    process dies.  A partial file a dead builder left is removed before the
    next build, so no crash leaves a second file for the run.  *processes*
    is as for :func:`build`.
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
            partial.write_text(
                _encode(roots, build(roots, processes=processes)),
                encoding="utf-8",
            )
            os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)
        return True
    finally:
        os.close(descriptor)


def load_record(
    directory: Path | None, roots: Sequence[Path], *, processes: int = 1
) -> dict[Path, FileFacts]:
    """The record of *roots*: read from *directory*, built there first if
    absent, or built in memory when *directory* is ``None``.  *processes*
    is as for :func:`build`.

    ``ValueError`` when *directory* already holds a record of other roots.
    """
    if directory is None:
        return build(roots, processes=processes)
    ensure_record(directory, roots, processes=processes)
    text = (directory / RECORD_NAME).read_text(encoding="utf-8")
    return _decode(text, roots)


@functools.cache
def _record_for(directory: Path | None) -> Mapping[Path, FileFacts]:
    """The corpus record for one run directory, loaded once per process.

    Built with the child budget whoever asks first: the collection hook, or
    a ratchet module that reads the record while it is imported for
    collection (a ``parametrize`` value), which comes first in any run that
    collects one.
    """
    return load_record(
        directory, _corpus.SCAN_ROOTS, processes=build_processes()
    )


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


def ensure_run_record() -> bool:
    """Build the current run's record now, unless it is built or there is
    no run.

    ``True`` when this call built it.  For the root ``conftest.py``'s
    collection hook, so the build is paid at collection, outside every
    test's time budget (TB-13-004), with the children
    :func:`build_processes` gives.
    """
    directory = run_directory.shared_run_directory()
    if directory is None:
        return False
    return ensure_record(
        directory, _corpus.SCAN_ROOTS, processes=build_processes()
    )


#: The package whose modules :func:`any_uses_record` follows: a module
#: outside it cannot reach the record.
_TEST_PACKAGE = "test."


def _owner(value: object) -> str | None:
    """The name of the module *value* is, or is defined in."""
    if isinstance(value, ModuleType):
        return value.__name__
    owner = getattr(value, "__module__", None)
    return owner if isinstance(owner, str) else None


def any_uses_record(modules: Iterable[ModuleType]) -> bool:
    """Whether any of *modules* reaches this module through what it binds.

    A module reaches it when one of its globals is this module, or a value
    defined here, or a module or value of another ``test`` module that
    reaches it (``_use_case_call_graph.py``, say).  Read from the bindings
    each module holds after import, so nothing is parsed or read.  A
    module that imports the record only inside a function is not seen: its
    first ask builds the record inside a test.
    """
    pending = [module.__name__ for module in modules]
    seen: set[str] = set()
    while pending:
        name = pending.pop()
        if name == __name__:
            return True
        if name in seen or not name.startswith(_TEST_PACKAGE):
            continue
        seen.add(name)
        module = sys.modules.get(name)
        if module is None:
            continue
        for value in list(vars(module).values()):
            owner = _owner(value)
            if owner is not None and owner not in seen:
                pending.append(owner)
    return False


# ---------------------------------------------------------------------------
# Questions the ratchets ask of the record.
# ---------------------------------------------------------------------------
def facts_of_source(source: str, package: str) -> FileFacts:
    """The facts of inline *source*, as if a module of *package*.

    For a ratchet's control: the check it runs over the record, run over a
    sample that breaks its rule.
    """
    return facts_of_tree(_corpus.parse_inline(source), package)


def names_in(
    names: Iterable[str], module: str, *, below_only: bool = False
) -> tuple[str, ...]:
    """The names in *names* that are *module* or one of its submodules,
    sorted; ``vultron.wire`` matches ``vultron.wire.x``, never
    ``vultron.wirex``.  With *below_only* the module itself is left out:
    ``from p import m`` names ``p.m`` exactly as ``import p.m`` does, so
    only a name below ``p.m`` tells an import of what ``m`` holds from an
    import of ``m`` for its side effects.
    """
    prefix = module + "."
    return tuple(
        sorted(
            name
            for name in names
            if name.startswith(prefix) or (name == module and not below_only)
        )
    )


def imports_module(
    facts: FileFacts, module: str, *, below_only: bool = False
) -> bool:
    """Whether a file imports *module* or a submodule, at any depth.

    Read from :attr:`FileFacts.imports`, which is what
    :func:`_corpus.imported_modules` finds: a deferred import inside a
    function counts, a relative one is resolved, ``from m import n`` names
    ``m.n`` too, and a call whose first argument is a module-name literal
    (``import_module("m")``) counts as an import of ``m``.  *below_only*
    is as for :func:`names_in`.
    """
    return bool(names_in(facts.imports, module, below_only=below_only))


def importers_of(
    module: str,
    files: Iterable[tuple[Path, FileFacts]],
    *,
    below_only: bool = False,
) -> Iterator[Path]:
    """The paths in *files* (``(path, facts)`` pairs, such as
    :func:`facts_under` gives) whose file imports *module* or a
    submodule; *below_only* is as for :func:`names_in`."""
    for path, facts in files:
        if imports_module(facts, module, below_only=below_only):
            yield path


def importers_where(
    violates: Callable[[str], bool], files: Iterable[tuple[Path, FileFacts]]
) -> Iterator[Path]:
    """The paths in *files* whose file imports a module *violates* holds
    for.

    The record's imports are the names :func:`_corpus.import_sites`
    reads, so these are exactly the files with such a site: a ratchet that
    reports lines parses only them.
    """
    for path, facts in files:
        if any(violates(name) for name in facts.imports):
            yield path


def callers_of(
    names: Iterable[str], files: Iterable[tuple[Path, FileFacts]]
) -> Iterator[Path]:
    """The paths in *files* whose file calls any of *names*, by a callee's
    trailing name (``m.f()`` calls ``f``).

    The files a ratchet about those calls must parse: a file that only
    imports or defines a name is not among them.
    """
    wanted = frozenset(names)
    for path, facts in files:
        if wanted.intersection(facts.calls):
            yield path


def relative_importers(
    module: str,
    *,
    under: Path,
    files: Iterable[tuple[Path, FileFacts]] | None = None,
    below_only: bool = False,
) -> frozenset[str]:
    """Repo-relative paths of the files under *under* that import *module*
    or a submodule: an import-boundary ratchet's whole scan.

    *files* defaults to the run's record of *under*, which must hold a
    file, so a moved root fails rather than passing on nothing; a ratchet's
    control passes sample facts instead (:func:`facts_of_source`).
    *below_only* is as for :func:`names_in`.
    """
    if files is None:
        files = list(facts_under(under))
        assert files, f"the fact record holds no file under {under}"
    return frozenset(
        path.relative_to(_corpus.REPO_ROOT).as_posix()
        for path in importers_of(module, files, below_only=below_only)
        if path.is_relative_to(under)
    )


def facts_of_paths(paths: Iterable[Path]) -> Iterator[tuple[Path, FileFacts]]:
    """``(path, facts)`` for each of *paths* the record holds, in order: a
    file that does not parse is left out, as every tree query leaves it
    out."""
    record = fact_record()
    for path in paths:
        facts = record.get(path)
        if facts is not None:
            yield path, facts


def files_or_record(
    under: Path, files: Iterable[tuple[Path, FileFacts]] | None
) -> Iterable[tuple[Path, FileFacts]]:
    """*files*, or the run's record of *under* when *files* is ``None``: a
    ratchet's scan reads the record, and its control passes sample facts
    (:func:`facts_of_source`) instead."""
    return facts_under(under) if files is None else files


def chosen(
    keep: Callable[[FileFacts], bool],
    *,
    under: Path,
    files: Iterable[tuple[Path, FileFacts]] | None = None,
) -> Iterator[Path]:
    """The recorded files under *under* whose facts *keep* holds for.

    *keep* states a condition every file the ratchet's walk could flag
    meets, so the files it leaves out need no parse.  *files* replaces the
    record, for a control.
    """
    for path, facts in files_or_record(under, files):
        if keep(facts):
            yield path


def trees_where(
    keep: Callable[[FileFacts], bool], *, under: Path
) -> Iterator[tuple[Path, ast.AST]]:
    """``(path, tree)`` for each file :func:`chosen` picks, parsed as it is
    yielded and kept by nothing here."""
    return _corpus.trees_of(chosen(keep, under=under))
