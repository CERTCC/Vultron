"""Shared source + AST corpus for test/architecture/ ratchet tests.

Lists the ``*.py`` files under ``vultron/`` and ``test/`` and reads each one's
text on first demand, never at import: a run that selects no ratchet reads
none of it (#6959).  A tree is parsed on demand for the call that asks and
kept by nothing here, so it lives only while its caller holds it.

Also reads ``docs/**/*.md`` text for ratchets that assert documentation prose
against code (:func:`docs_mentioning`, :func:`all_docs`), and the Markdown, YAML
and text files under ``specs/``, ``notes/`` and ``vultron/`` for terminology
ratchets (:func:`all_prose`), each tier in one pass on its first query.  Text
has no parse tier because these ratchets match on text.

``_fact_record.py`` holds the compact per-file summary of the same Python
files, built once per run: a ratchet that needs only imports, calls,
classes, decorators or strings asks it and parses nothing, and one that
needs a body narrows the files it parses through it.

See ``notes/architecture-ratchet-corpus.md`` for the full design rationale and
performance measurements.

Spec: ``specs/testability.yaml`` TB-13-001 through TB-13-003.
"""

import ast
import contextlib
import functools
import gc
import inspect
import os
import re
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

#: Repository root (two levels above ``test/architecture/``).
REPO_ROOT = Path(__file__).parents[2]

#: The trees the Python tier lists.
SCAN_ROOTS = (REPO_ROOT / "vultron", REPO_ROOT / "test")

_DOCS_ROOT = REPO_ROOT / "docs"


# ---------------------------------------------------------------------------
# Text caches -- each file is read on first demand and kept for the process.
#
# Nothing is read at import (#6959): the root ``conftest.py`` and every
# ratchet module import this one, and reading ~100 MiB of text in each xdist
# worker was paid by every run, needed or not.  A first query reads inside the
# test that makes it; the whole Python corpus reads in well under a second.
#
# ``UnicodeDecodeError`` is not an ``OSError``, so letting one escape would
# error out the ratchet that asked rather than skipping a single file.  Every
# read therefore goes through :func:`_read_into`, which skips an unreadable
# file of either kind.
# ---------------------------------------------------------------------------
def _read_into(cache: dict[Path, str], path: Path) -> None:
    """Cache *path*'s UTF-8 text, or skip it if it cannot be read as such."""
    try:
        cache[path] = path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        pass


#: Python source read so far, by path.
_source_cache: dict[Path, str] = {}
#: Listed Python files whose text cannot be read, so they are tried once.
_unreadable: set[Path] = set()


def _source(path: Path) -> str | None:
    """The text of listed Python file *path*, read on first demand.

    ``None`` for a path the corpus does not list, or a file that cannot be
    read as UTF-8: both are left out of every text and tree query.
    """
    text = _source_cache.get(path)
    if text is None and path not in _unreadable and path in _listed():
        _read_into(_source_cache, path)
        text = _source_cache.get(path)
        if text is None:
            _unreadable.add(path)
    return text


def read_once(path: Path) -> str | None:
    """The text of *path* without caching it, or the cached text if held.

    For a one-pass scan over every file, such as the fact-record build,
    which must not leave the whole corpus's text behind in its process.
    """
    held = _source_cache.get(path)
    if held is not None:
        return held
    scratch: dict[Path, str] = {}
    _read_into(scratch, path)
    return scratch.get(path)


@functools.cache
def _listing() -> tuple[tuple[str, Path], ...]:
    """The corpus's Python paths in ``Path`` order, each with its string.

    Listed on first demand and computed once: sorting ``Path`` objects and
    calling ``Path.relative_to`` per file on every query cost ~0.1 s per
    call, which a ratchet with several queries pays inside its time budget.
    Listing reads no file text.
    """
    paths = sorted(
        py_file
        for root in SCAN_ROOTS
        for py_file in root.rglob("*.py")
        if "__pycache__" not in py_file.parts
    )
    return tuple((str(path), path) for path in paths)


@functools.cache
def _listed() -> frozenset[Path]:
    """The listed paths, for a membership test."""
    return frozenset(path for _, path in _listing())


def _paths_under(under: Path) -> Iterator[Path]:
    """Listed paths at or below *under*, in sorted order (string prefix test)."""
    root = str(under)
    prefix = root.rstrip(os.sep) + os.sep
    for text, path in _listing():
        if text == root or text.startswith(prefix):
            yield path


def _readable_under(under: Path) -> Iterator[tuple[Path, str]]:
    """``(path, source)`` for each readable listed file at or below *under*."""
    for path in _paths_under(under):
        source = _source(path)
        if source is not None:
            yield path, source


# ---------------------------------------------------------------------------
# Markdown text for ``docs/``, for ratchets that assert docs prose against
# code.  Markdown needs no parse step, so the tier reads in one pass on its
# first query: ~556 files / 2.8 MB in ~0.03 s.
#
# No directory is excluded.  The ``*.md`` glob already skips the only
# non-authored content under ``docs/`` -- the gitignored ``.codebase-scan.txt``
# artifacts -- while ``docs/reference/codebase/`` holds eight tracked, authored
# reference pages that docs ratchets must be able to see.
# ---------------------------------------------------------------------------
@functools.cache
def _docs() -> dict[Path, str]:
    """Every ``docs/**/*.md`` file's text, read on the first docs query."""
    cache: dict[Path, str] = {}
    for md_file in sorted(_DOCS_ROOT.rglob("*.md")):
        _read_into(cache, md_file)
    return cache


# ---------------------------------------------------------------------------
# Prose text -- the authored, non-Python text outside ``docs/`` that
# terminology ratchets scan: ``specs/`` (YAML), ``notes/`` (Markdown), and
# the Markdown, YAML and text files that live beside the code in ``vultron/``
# (per-directory ``AGENTS.md``, the message-semantics occasion registry).
# Read in one pass on the first prose query, like the docs tier.
# ---------------------------------------------------------------------------
_PROSE_ROOTS = [
    REPO_ROOT / "specs",
    REPO_ROOT / "notes",
    REPO_ROOT / "vultron",
]

_PROSE_SUFFIXES = frozenset({".md", ".yaml", ".yml", ".txt"})


@functools.cache
def _prose() -> dict[Path, str]:
    """Every prose file's text, read on the first prose query."""
    cache: dict[Path, str] = {}
    for root in _PROSE_ROOTS:
        for prose_file in sorted(root.rglob("*")):
            if (
                prose_file.suffix not in _PROSE_SUFFIXES
                or "__pycache__" in prose_file.relative_to(root).parts
                or not prose_file.is_file()
            ):
                continue
            _read_into(cache, prose_file)
    return cache


# ---------------------------------------------------------------------------
# Trees -- parsed on demand, never kept (#6959).
#
# The corpus holds no tree.  Each tree query parses the file and hands the
# tree to its caller, which drops it when the call that asked is done.  A
# tree cache, even one held for a single test module, was most of a busy
# xdist worker's peak (#6944): 2,214 trees in a one-process run of
# ``test/architecture``, the process at 1,710 MiB.  What outlives a call is a
# summary: the per-run fact record (``_fact_record.py``), or a path.  A
# ratchet narrows the files it parses through the record or a substring
# prefilter first (TB-13-002, TB-13-008); a parse costs about a second per
# 7 MB of source.
# ---------------------------------------------------------------------------
def _parse(path: Path, read: Callable[[Path], str | None]) -> ast.AST | None:
    """A fresh parse of what *read* gives for *path*.

    ``None`` for a file *read* gives no text for, or that does not parse.
    """
    source = read(path)
    if source is None:
        return None
    try:
        return ast.parse(source, filename=str(path))
    except SyntaxError:
        return None


def _get_tree(path: Path) -> ast.AST | None:
    """A fresh parse of listed file *path*, its text kept for the process."""
    return _parse(path, _source)


def _read_listed_once(path: Path) -> str | None:
    """:func:`read_once` for a listed path, ``None`` for any other."""
    return read_once(path) if path in _listed() else None


def parse_once(path: Path) -> ast.AST | None:
    """Parse listed file *path* holding neither its text nor its tree.

    Text the process already holds is reused.  For a one-pass scan over
    every file that keeps only a summary, such as the fact-record build
    (``_fact_record.py``): it leaves no corpus behind in its process.
    ``None`` for a file that is not listed, cannot be read, or does not
    parse.
    """
    return _parse(path, _read_listed_once)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def paths_under(under: Path) -> Iterator[Path]:
    """Listed ``.py`` paths at or below *under*, in sorted order, unread.

    Listing reads no text, so a file that cannot be read as UTF-8 is listed
    here though every text and tree query leaves it out.
    """
    return _paths_under(under)


def modules_under(under: Path) -> tuple[Path, ...]:
    """:func:`paths_under` without package ``__init__.py`` files.

    A tuple of paths, not trees, so a ratchet can keep it as a module global
    or a ``parametrize`` value (#6944).
    """
    return tuple(
        path for path in _paths_under(under) if path.name != "__init__.py"
    )


def in_repo(paths: Iterable[Path]) -> tuple[Path, ...]:
    """Return *paths*, asserting each lies under :data:`REPO_ROOT`.

    For paths found through the import system, such as a scenario's
    ``source_files``: an interpreter importing ``vultron`` from another
    checkout would otherwise hand a ratchet files the corpus never cached.
    """
    found = tuple(paths)
    outside = [path for path in found if not path.is_relative_to(REPO_ROOT)]
    assert not outside, (
        f"{outside[:3]} lie outside {REPO_ROOT}: vultron is imported from "
        "another checkout; run the suite with PYTHONPATH= uv run pytest"
    )
    return found


def tree_of(path: Path) -> ast.AST:
    """A fresh parse of corpus file *path*, for a ratchet that has already
    chosen it, by the record or by its text (``SyntaxError`` if it is absent
    or does not parse).  Nothing keeps the tree: a test that reads one file
    twice parses it twice, so read it once and pass the tree on."""
    tree = _get_tree(path)
    if tree is None:
        raise SyntaxError(f"{path} does not parse")
    return tree


def files_mentioning(
    *fragments: str, under: Path
) -> Iterator[tuple[Path, ast.AST]]:
    """Yield ``(path, tree)`` for each readable listed file under *under*
    containing any fragment.

    Applies a plain substring prefilter before parsing — O(n) over source
    bytes, keeping per-ratchet cost proportional to match count rather than
    total file count (TB-13-001, TB-13-002, TB-13-008).  Each tree is parsed
    as it is yielded and kept by nothing here, so a scan that takes each
    tree's answer before asking for the next holds one tree at a time.
    """
    for path, source in _readable_under(under):
        if not any(fragment in source for fragment in fragments):
            continue
        tree = _get_tree(path)
        if tree is not None:
            yield path, tree


def trees_of(paths: Iterable[Path]) -> Iterator[tuple[Path, ast.AST]]:
    """Yield ``(path, tree)`` for each of *paths* that parses, parsed as
    yielded.

    For a ratchet that chose its files from the fact record
    (``_fact_record.py``), which answers without a parse: only the files
    the record names are parsed, so the record's selection is the
    prefilter (TB-13-002).  A file chosen by a call or a string literal
    holds that name or literal as plain text.  One chosen by an import may
    not hold the module's dotted path: the record resolves a relative
    import, so ``from ..adapters import x`` names ``vultron.core.adapters``.
    """
    for path in paths:
        tree = _get_tree(path)
        if tree is not None:
            yield path, tree


def all_trees(under: Path) -> Iterator[tuple[Path, ast.AST]]:
    """Yield ``(path, tree)`` for every listed ``.py`` file under *under*
    that parses, each parsed as it is yielded.

    Escape hatch for ratchets that have no useful prefilter fragment.
    TB-13-002.  As with :func:`files_mentioning`, take each tree's answer
    before asking for the next, so the scan holds one tree at a time.
    """
    return trees_of(_paths_under(under))


def sources_mentioning(
    *fragments: str, under: Path
) -> Iterator[tuple[Path, str]]:
    """Yield ``(path, source)`` for files under *under* containing any fragment.

    For ratchets that scan source lines rather than AST nodes.
    """
    for path, source in _readable_under(under):
        if any(fragment in source for fragment in fragments):
            yield path, source


def all_sources(under: Path) -> Iterator[tuple[Path, str]]:
    """Yield ``(path, source)`` for every readable listed ``.py`` file under *under*."""
    yield from _readable_under(under)


def docs_mentioning(*fragments: str) -> Iterator[tuple[Path, str]]:
    """Yield ``(path, text)`` for cached ``docs/**/*.md`` containing any fragment.

    The markdown counterpart to :func:`sources_mentioning`. Use this rather than
    globbing ``docs/`` directly, so docs ratchets route through the shared
    cache like their Python siblings (TB-13-003).
    """
    docs = _docs()
    for path in sorted(docs):
        text = docs[path]
        if any(fragment in text for fragment in fragments):
            yield path, text


def all_docs() -> Iterator[tuple[Path, str]]:
    """Yield ``(path, text)`` for every cached ``docs/**/*.md`` file."""
    docs = _docs()
    for path in sorted(docs):
        yield path, docs[path]


def all_prose() -> Iterator[tuple[Path, str]]:
    """Yield ``(path, text)`` for every cached prose file.

    Prose is the authored non-Python text under ``specs/``, ``notes/`` and
    ``vultron/``: Markdown, YAML and plain text.  ``docs/`` has its own cache
    (:func:`all_docs`) and Python source has :func:`all_sources`, so a ratchet
    that scans every authored word combines the three.
    """
    prose = _prose()
    for path in sorted(prose):
        yield path, prose[path]


@contextlib.contextmanager
def gc_paused() -> Iterator[None]:
    """Pause the cyclic garbage collector for a burst of AST allocation.

    A scan that parses and walks a few hundred modules allocates hundreds of
    thousands of nodes, and each allocation threshold triggers a collection
    whose cost grows with the whole pytest heap rather than with the scan:
    inside a full suite run that doubled the commit-inventory derivation.
    Nothing the scan allocates is cyclic garbage, so pausing loses nothing;
    the previous state is restored on exit, so nesting is safe.  Use as a
    decorator (``@gc_paused()``) or a ``with`` block around a derivation,
    never around a test body.
    """
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was_enabled:
            gc.enable()


def source_of(path: Path) -> str:
    """The cached source text of a corpus file *path* (``KeyError`` if absent).

    For a ratchet that holds a ``(path, tree)`` pair from
    :func:`files_mentioning` and needs the text too — to find the lines a
    fragment sits on, say — without reading the file again (TB-13-001).
    """
    source = _source(path)
    if source is None:
        raise KeyError(path)
    return source


def parse_inline(source: str, filename: str = "<inline>") -> ast.AST:
    """Parse a short inline source string.

    Provided so test siblings can avoid importing ``ast`` directly, keeping
    the hygiene ratchet (TB-13-009) unambiguous.
    """
    return ast.parse(source, filename=filename)


def package_of(path: Path) -> str:
    """The dotted package a module at *path* (under the repo root) belongs to.

    ``a/b.py`` and ``a/__init__.py`` both belong to package ``a``, which is
    what a relative import in either resolves against.
    """
    parts = path.relative_to(REPO_ROOT).with_suffix("").parts
    return ".".join(parts[:-1])


def resolve_import(module: str, level: int, package: str) -> str:
    """The absolute module a ``from`` import names, resolving a relative one.

    *level* is the import's leading-dot count and *package* the importing
    module's package (:func:`package_of`).
    """
    if level == 0:
        return module
    base = package.split(".")
    base = base[: len(base) - (level - 1)] if level > 1 else base
    return ".".join([*base, module] if module else base)


def _string_arg(call: ast.Call, position: int, keyword: str) -> str | None:
    """A string-literal argument of *call*, by keyword or position."""
    for kw in call.keywords:
        if kw.arg == keyword:
            value = kw.value
            break
    else:
        if len(call.args) <= position:
            return None
        value = call.args[position]
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    return None


def node_import_names(node: ast.AST, package: str) -> list[str]:
    """The absolute module names one node imports, as :func:`import_sites`
    reads them (empty for a node that imports nothing)."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        module = resolve_import(node.module or "", node.level, package)
        return [module, *(f"{module}.{alias.name}" for alias in node.names)]
    if isinstance(node, ast.Call):
        name = _string_arg(node, 0, "name")
        if name is None:
            return []
        anchor = _string_arg(node, 1, "package") or package
        level = len(name) - len(name.lstrip("."))
        return [resolve_import(name.lstrip("."), level, anchor)]
    return []


def import_sites(tree: ast.AST, package: str) -> list[tuple[str, int]]:
    """Every absolute module name an import anywhere in *tree* names, by line.

    Deferred imports inside a function count, relative imports are resolved
    against *package*, and ``from m import n`` yields both ``m`` and ``m.n``,
    so ``from vultron.core import case_states`` names the package it imports.
    Any call whose first argument (or ``name=``) is a string literal counts as
    an import by name, whatever the callee is called, so ``import_module``
    and ``__import__``, aliased or not, do not slip through; its ``package``
    argument anchors a relative name.
    """
    return [
        (name, node_line(node))
        for node in ast.walk(tree)
        for name in node_import_names(node, package)
    ]


def imported_modules(tree: ast.AST, package: str) -> frozenset[str]:
    """The names :func:`import_sites` finds in *tree*, without their lines."""
    return frozenset(name for name, _line in import_sites(tree, package))


def walk(tree: ast.AST) -> Iterator[ast.AST]:
    """Every node in *tree*, each one before its children; sibling order is
    not promised.

    ``_fact_record.facts_of_tree`` relies on the parent-first order: it marks
    a docstring when it sees the holder, before it reaches the constant.
    ``ast.walk`` without its breadth-first queue and per-node
    ``iter_child_nodes`` generator, which the fact-record build pays for
    every node of the corpus once per run (``_fact_record.py``).
    """
    pending = [tree]
    pop = pending.pop
    push = pending.append
    while pending:
        node = pop()
        yield node
        for field in node._fields:
            value = getattr(node, field, None)
            if type(value) is list:
                for child in value:
                    if isinstance(child, ast.AST):
                        push(child)
            elif isinstance(value, ast.AST):
                push(value)


def callee_name(func: ast.expr) -> str | None:
    """The bare name a call's ``func`` names: ``f`` for ``f()`` and
    ``m.f()``, ``None`` for any other callee."""
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def node_line(node: ast.AST) -> int:
    """Source line of *node*, ``0`` when the node type carries none.

    ``ast.AST`` itself does not declare ``lineno``, so ratchets that report a
    site per matched node go through this rather than reaching for the
    attribute directly.
    """
    return getattr(node, "lineno", 0)


#: Identifier tokens inside a quoted annotation, for :func:`trailing_names`.
_QUOTED_IDENTIFIER = re.compile(r"[A-Za-z_]\w*")


def trailing_names(node: ast.expr | None) -> frozenset[str]:
    """Every identifier *node* mentions, an attribute by its trailing name.

    For ratchets that decide whether an annotation or an argument names a
    class, without resolving the binding: ``X``, ``mod.X`` and the quoted
    forward reference ``"mod.X | None"`` all yield ``X``.

    A quoted annotation is **tokenised**, not split on ``.``: a subscript or a
    union inside the quotes (``"StoryProp[str] | None"``) is one string
    ``Constant``, so taking it whole — or taking only what follows the last
    dot — yields a name no membership test matches, and the ratchet goes
    quiet on one pair of quotes (#5598).
    """
    if node is None:
        return frozenset()
    found: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            found.add(child.id)
        elif isinstance(child, ast.Attribute):
            found.add(child.attr)
        elif isinstance(child, ast.Constant) and isinstance(child.value, str):
            found.update(_QUOTED_IDENTIFIER.findall(child.value))
    return frozenset(found)


def top_level_names(node: ast.expr | None) -> frozenset[str]:
    """The names *node* spells at its own top level, not inside a subscript.

    For a ratchet asking "is this annotation *this* class?" rather than "does
    it mention it anywhere": ``X`` and ``mod.X`` yield ``X``, ``X[int]``
    yields ``X`` (the subscripted value, not its arguments), a union yields
    each operand's own top-level name, and a quoted annotation is re-parsed
    and read the same way.

    The difference from :func:`trailing_names` is load-bearing in both
    directions. ``Callable[[X], None]`` yields ``Callable`` here and ``X``
    there, so a reading that asks the narrow question through the wide helper
    treats a parameter that *takes a function over* ``X`` as a parameter *of*
    ``X`` — a subject it was never meant to judge (#5598).
    """
    if node is None:
        return frozenset()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            inner = ast.parse(node.value, filename="<annotation>")
        except SyntaxError:
            return frozenset()
        body = getattr(inner, "body", None)
        first = body[0] if body else None
        return top_level_names(getattr(first, "value", None))
    if isinstance(node, ast.Name):
        return frozenset({node.id})
    if isinstance(node, ast.Attribute):
        return frozenset({node.attr})
    if isinstance(node, ast.Subscript):
        return top_level_names(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return top_level_names(node.left) | top_level_names(node.right)
    return frozenset()


def parameters_of(
    fn: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda,
) -> tuple[ast.arg, ...]:
    """Every parameter *fn* declares, in declaration order.

    Positional-only, then positional-or-keyword, then keyword-only, then
    ``*args`` and ``**kwargs`` when present.  One reading of the five
    ``ast.arguments`` slots, so a ratchet that judges each parameter cannot
    silently omit one of them.
    """
    args = fn.args
    return tuple(
        arg
        for arg in (
            *args.posonlyargs,
            *args.args,
            *args.kwonlyargs,
            args.vararg,
            args.kwarg,
        )
        if arg is not None
    )


def defaults_of(
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
) -> Iterator[tuple[ast.arg, ast.expr, int | None]]:
    """Each defaulted parameter of *fn*, with its default and its position.

    The position is the declared index a *caller* would write the argument at,
    or ``None`` for a keyword-only parameter, which no positional argument can
    reach.

    One reading of the two encodings ``ast.arguments`` uses: ``defaults``
    aligns with the *tail* of the positional parameters, while ``kw_defaults``
    aligns element-wise with the keyword-only ones and carries ``None`` where
    there is no default at all.  Every reading in this package goes through
    here, because a caller that rediscovers the tail alignment gets the
    off-by-one wrong eventually.
    """
    args = fn.args
    positional = [*args.posonlyargs, *args.args]
    first = len(positional) - len(args.defaults)
    for order, (argument, default) in enumerate(
        zip(positional[first:], args.defaults, strict=True)
    ):
        yield argument, default, first + order
    for argument, kw_default in zip(
        args.kwonlyargs, args.kw_defaults, strict=True
    ):
        if kw_default is not None:
            yield argument, kw_default, None


def defaulted_parameters(
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
) -> frozenset[str]:
    """The names of *fn*'s parameters that carry a default of any value.

    For the narrower question of which parameters default to ``None`` and at
    what caller index, see ``_guard_reachability.none_defaulted_params``;
    both read the slots through :func:`defaults_of`.
    """
    return frozenset(argument.arg for argument, _, _ in defaults_of(fn))


# ---------------------------------------------------------------------------
# Definition lookup — the AST node for a live function object.
# ---------------------------------------------------------------------------
@functools.cache
def _cached_path(source_file: str) -> Path | None:
    """The corpus key for *source_file*, resolving symlinks only on a miss.

    Cached: a miss resolves every corpus path, and the listing never
    changes once made.
    """
    found = Path(source_file)
    if found in _listed():
        return found
    resolved = found.resolve()
    return next(
        (path for _, path in _listing() if path.resolve() == resolved), None
    )


def _definitions_in(
    path: Path,
) -> dict[int, ast.FunctionDef | ast.AsyncFunctionDef]:
    """Every function definition in a fresh parse of *path*, keyed by each
    line it starts on.

    A decorated function's code object starts on its first decorator, an
    undecorated one on ``def``; both lines index the node.  Only statement
    bodies are searched — a definition is always a statement — so no
    expression subtree is visited.  The index is not kept: the node a caller
    takes holds its own subtree, and the rest of the tree is freed.
    """
    index: dict[int, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    tree = _get_tree(path)
    pending: list[ast.AST] = [tree] if tree is not None else []
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            index[node.lineno] = node
            if node.decorator_list:
                index[node.decorator_list[0].lineno] = node
        for field in ("body", "orelse", "finalbody", "handlers", "cases"):
            children = getattr(node, field, None)
            if isinstance(children, list):
                pending.extend(children)
    return index


def definition_at(
    path: Path, line: int
) -> ast.FunctionDef | ast.AsyncFunctionDef:
    """The function definition in corpus file *path* that starts on *line*.

    For a ratchet that names a definition by place (a module global or a
    ``parametrize`` value, which must not hold a node, #6944) and reads the
    node in the test.  *line* is the ``def`` line or the first decorator's.
    ``KeyError`` if no definition starts there.
    """
    return _definitions_in(path)[line]


def function_place(
    fn: object, mentioning: tuple[str, ...] = ()
) -> tuple[Path, int] | None:
    """``(path, line)`` of the live function *fn*'s definition, parsing
    nothing: the corpus file it is in and the line its code starts on (the
    ``def`` line, or the first decorator's).

    With *mentioning*, a file containing none of the fragments gives
    ``None``, as :func:`files_mentioning` skips it (TB-13-002, TB-13-008).
    ``None`` too for a function outside ``vultron/`` and ``test/``, without
    a code object, or in a file that cannot be read.  For a ratchet that
    asks about many functions of one file: group them by path, parse the
    file once (:func:`definitions_by_line`), and keep a summary.
    """
    try:
        fn = inspect.unwrap(fn)  # type: ignore[arg-type]
    except ValueError:
        return None
    code = getattr(fn, "__code__", None)
    if code is None:
        return None
    path = _cached_path(code.co_filename)
    if path is None:
        return None
    source = _source(path)
    if source is None:
        return None
    if mentioning and not any(f in source for f in mentioning):
        return None
    return path, code.co_firstlineno


def definitions_by_line(
    path: Path,
) -> dict[int, ast.FunctionDef | ast.AsyncFunctionDef]:
    """Every function definition in a fresh parse of corpus file *path*,
    keyed by each line it starts on (:func:`function_place`'s line)."""
    return _definitions_in(path)


def function_definition(
    fn: object, mentioning: tuple[str, ...] = ()
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """The AST definition of the live function *fn*, if in the corpus.

    For ratchets that start from a live object (a routed use case, a factory)
    rather than from a file scan: the definition comes from a parse of the
    corpus's text, so no source is re-read through ``inspect`` (TB-13-001,
    TB-13-003).  Each call parses the file afresh: a ratchet asking about
    many functions groups them with :func:`function_place` instead.
    *mentioning* and ``None`` are as for :func:`function_place`.
    """
    place = function_place(fn, mentioning)
    if place is None:
        return None
    path, line = place
    return _definitions_in(path).get(line)


# ---------------------------------------------------------------------------
# Text-only call graph — a by-name fixed point that parses nothing.
# ---------------------------------------------------------------------------
#: A top-level ``def`` or ``class`` line.
_TOP_LEVEL_DEFINITION = re.compile(
    r"^(?:async\s+def|def|class)\s+(\w+)", re.MULTILINE
)
_IDENTIFIER = r"[A-Za-z_]\w*"
#: An import alias line: ``from m import a as b``, or ``a as b,`` inside a
#: parenthesised import as ruff formats it.  Matched only on a line already
#: found to contain ``" as "``: a multiline regex over every module costs
#: more than the rest of the fixed point.
_IMPORT_ALIAS = re.compile(
    rf"[ \t]*(?:from [\w.]+ import )?({_IDENTIFIER}) as ({_IDENTIFIER}),?"
)
#: A top-level assignment alias: ``b = a``.
_ASSIGNMENT_ALIAS = re.compile(
    rf"^({_IDENTIFIER}) = ({_IDENTIFIER})$", re.MULTILINE
)
_DEFINING_PREFIXES = ("def ", "class ")


def called_names(span: str) -> frozenset[str]:
    """Every identifier written directly before a ``(`` in *span*.

    Splits on ``(`` and takes each chunk's trailing identifier, skipping the
    name a ``def`` or ``class`` line defines — several times faster than a
    regex, which retries at every position of a mostly-prose file.  An
    attribute call counts by its attribute (``dl.save(`` → ``save``).
    """
    names: set[str] = set()
    for chunk in span.split("(")[:-1]:
        end = len(chunk)
        start = end
        while start and (
            chunk[start - 1].isalnum() or chunk[start - 1] == "_"
        ):
            start -= 1
        if start == end or chunk[start].isdigit():
            continue
        if chunk.endswith(_DEFINING_PREFIXES, 0, start):
            continue
        names.add(chunk[start:end])
    return frozenset(names)


def definition_summaries(
    source: str, *, classes: bool = True
) -> Iterator[tuple[str, frozenset[str]]]:
    """``(name, called names)`` for each top-level definition in *source*.

    Text, not AST: a definition's span runs to the next top-level definition,
    and every ``name(`` in it counts as a call.  Both over-approximate (a
    trailing module statement, a name in a string, a class's every method).
    A top-level alias (``import a as b``, ``b = a``) is summarised as a
    definition of ``b`` that calls ``a``, so a call through the alias is
    still followed.  With *classes* ``False`` only functions are summarised:
    a class span holds every method, so one writing method would make every
    caller of the class look like a writer.
    """
    starts = list(_TOP_LEVEL_DEFINITION.finditer(source))
    ends = [match.start() for match in starts[1:]] + [len(source)]
    for match, end in zip(starts, ends[: len(starts)], strict=True):
        if classes or not match.group(0).startswith("class"):
            yield match.group(1), called_names(source[match.end() : end])
    for alias, original in aliases(source):
        yield alias, frozenset({original})


def class_spans(source: str) -> Iterator[tuple[str, frozenset[str], str]]:
    """``(name, base names, span)`` for each top-level class in *source*.

    Text, not AST, like :func:`definition_summaries`: the span runs to the
    next top-level definition, and the bases are the identifiers in the
    ``class Name(...)`` header.  For a ratchet that narrows the classes it
    must parse before it walks them (TB-13-008).
    """
    starts = list(_TOP_LEVEL_DEFINITION.finditer(source))
    ends = [match.start() for match in starts[1:]] + [len(source)]
    for match, end in zip(starts, ends[: len(starts)], strict=True):
        if not match.group(0).startswith("class"):
            continue
        span = source[match.end() : end]
        header = span[: span.find(":")] if ":" in span else ""
        bases = frozenset(re.findall(_IDENTIFIER, header))
        yield match.group(1), bases, span


def aliases(source: str) -> Iterator[tuple[str, str]]:
    """``(alias, original)`` for each top-level alias in *source*.

    Covers both module-level shapes a ratchet that follows a name has to
    know about: ``ALIAS = ORIGINAL`` at module level, and
    ``from m import ORIGINAL as ALIAS``.
    """
    for assignment in _ASSIGNMENT_ALIAS.finditer(source):
        if assignment.group(1) != assignment.group(2):
            yield assignment.group(1), assignment.group(2)
    position = source.find(" as ")
    while position != -1:
        start = source.rfind("\n", 0, position) + 1
        end = source.find("\n", position)
        end = len(source) if end == -1 else end
        imported = _IMPORT_ALIAS.fullmatch(source, start, end)
        if imported is not None and imported.group(1) != imported.group(2):
            yield imported.group(2), imported.group(1)
        position = source.find(" as ", end)


def names_reaching(
    seeds: frozenset[str], *, under: Path, classes: bool = True
) -> frozenset[str]:
    """Top-level names under *under* whose definition may call a *seed*.

    A fixed point by name over source text (:func:`definition_summaries`):
    start from *seeds*, then add every definition whose span calls a name
    already in the set.  It reads each module's text once and parses none,
    so it needs no prefilter; its result is meant to *be* the prefilter of a
    precise walk (TB-13-002, TB-13-008).  It over-approximates — by name,
    not by resolution — and the walk decides.  A definition nested in an
    ``if`` or ``try`` block is not top-level here, so it is not followed.
    """
    summaries = [
        summary
        for _, source in all_sources(under=under)
        for summary in definition_summaries(source, classes=classes)
    ]
    names: set[str] = set()
    while found := {
        name
        for name, called in summaries
        if name not in names and called & (seeds | names)
    }:
        names |= found
    return frozenset(names)
