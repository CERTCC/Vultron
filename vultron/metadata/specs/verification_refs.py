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
"""The mechanical half of MS-10-009: tests a ``verification:`` clause names.

A ``verification:`` clause is a claim about the suite. Whether the named check
*inspects* the property stays a review judgment, but three parts of the claim
can be read off the tree:

- **The named test exists** (MS-10-010). A pytest node such as
  ``test/x/test_y.py::TestZ::test_w`` must resolve, segment by segment, in
  that file, and a bare ``test_<name>`` token must name a function, class or
  module in the test files or directories the clause names, or anywhere in the
  test tree when it names none. A missing *file* is MS-15-001's to report, so
  a node in a missing file is not reported twice.
- **The named test carries the marker** (MS-10-011). When the clause of a
  ``protocol`` or ``foundation`` requirement names test files, at least one of
  them carries ``@pytest.mark.spec("<ID>")``. A clause naming no test file is
  left to the SR-05-005 marker guard.
- **An implementer-kind clause names a test file, not only a directory**
  (MS-10-043). A ``protocol`` or ``foundation`` clause such as "integration
  tests in ``test/demo/`` confirm ..." names no check a reader can find, and
  it slips past the marker check above, which reads only files.

``spec-lint`` reports the first and third checks corpus-wide as hard errors.
The second has a backlog, so it is held back two ways instead: ``spec-lint
--changed-since REF`` fails each requirement the branch changed (see
:func:`changed_requirement_ids`), and a growth guard under
``test/architecture/`` fails each requirement a PR adds to the set.

Requirements: specs/meta-specifications.yaml MS-10-009 through MS-10-011 and
MS-10-043.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from vultron.metadata.base import iter_tree_texts
from vultron.metadata.specs.marked_tests import marked_spec_ids
from vultron.metadata.specs.registry import SpecRegistry, load_registry
from vultron.metadata.specs.schema import (
    IMPLEMENTER_KINDS,
    BehavioralSpec,
    StatementSpec,
)

#: Repository-relative directories that hold test modules.
TEST_ROOTS: tuple[str, ...] = ("test", "integration_tests")

#: A ``.py`` path, optionally followed by a pytest node suffix (``::A::b``).
_PY_REF_RE = re.compile(
    r"(?<![\w./-])((?:[\w.-]+/)*[\w.-]+\.py)((?:::[\w]+(?:\[[^\]\s]*\])?)+)?"
)
#: The test roots as one regex alternation, so the path patterns below
#: follow :data:`TEST_ROOTS`.
_ROOTS_ALT = "|".join(map(re.escape, TEST_ROOTS))
#: A directory under a test root, written with its trailing slash.
_DIR_REF_RE = re.compile(
    rf"(?<![\w./-])((?:{_ROOTS_ALT})/[\w./-]*/)(?![\w.-])"
)
#: A bare ``test_<name>`` token. Not part of a path or node (no ``/``, ``.``
#: or ``:`` before it), not a file or attribute (no ``.x`` after it). A
#: trailing ``*`` makes it a prefix pattern.
_NAME_RE = re.compile(r"(?<![\w/.:-])(test_\w+)(\*?)(?!\w|\.\w)")
_PARAM_RE = re.compile(r"\[[^\]]*\]$")

Spec = BehavioralSpec | StatementSpec


@dataclass(frozen=True)
class IndexedTestFile:
    """What one test file defines, as far as a clause can name it.

    Attributes:
        nodes: pytest-addressable names: top-level functions and classes, and
            ``Class::member`` paths through nested classes.
        names: Every function or class name anywhere in the file, and the
            module's own stem.
        source: The file text, read for ``@pytest.mark.spec`` markers.
        path: The file's path, named if *source* does not parse.
    """

    nodes: frozenset[str]
    names: frozenset[str]
    source: str
    path: str

    @cached_property
    def marked_ids(self) -> frozenset[str]:
        """The spec IDs the file's ``@pytest.mark.spec`` markers name.

        Parsed once per file, and only for a file some clause names: one
        test file is named by many clauses. Marker text inside a string
        literal is not a marker.

        Raises:
            SyntaxError: The file has ``mark.spec`` text and does not parse;
                the error names the file.
        """
        return marked_spec_ids(self.source, self.path)


#: A ``def`` or ``class`` statement, with its indentation.
_DEF_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?:async[ \t]+)?(?P<kw>def|class)[ \t]+(?P<name>\w+)",
    re.MULTILINE,
)


def index_module(path: Path, source: str) -> IndexedTestFile:
    """Index the names *source* (the text of *path*) defines.

    A line scan, not a parse: indexing the whole test tree runs on every
    ``spec-lint``, and ``ast.parse`` of it costs seconds. A node path follows
    the chain of enclosing classes by indentation; a ``def`` inside a function
    is a name but not a node. A ``def`` written inside a string is read as code:
    it adds a name, and one at a shallower indent than its class ends that class
    early. Test sources do not do this, and the corpus check would report it.
    """
    nodes: set[str] = set()
    names: set[str] = {path.stem}
    #: Open scopes as ``(indent, node path or None)``; ``None`` is a function.
    stack: list[tuple[int, str | None]] = []
    for match in _DEF_RE.finditer(source):
        indent = len(match.group("indent").expandtabs())
        name = match.group("name")
        names.add(name)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if not stack:
            node_path: str | None = name
        elif (parent := stack[-1][1]) is not None:
            node_path = f"{parent}::{name}"
        else:
            node_path = None
        if node_path is not None:
            nodes.add(node_path)
        is_class = match.group("kw") == "class"
        stack.append((indent, node_path if is_class else None))
    return IndexedTestFile(
        frozenset(nodes), frozenset(names), source, path.as_posix()
    )


@dataclass
class SuiteIndex:
    """Every test module under :data:`TEST_ROOTS`, keyed by relative path."""

    modules: Mapping[str, IndexedTestFile] = field(default_factory=dict)

    @classmethod
    def build(cls, repo_root: Path) -> SuiteIndex:
        """Index each ``*.py`` file under the test roots of *repo_root*."""
        return cls(
            {
                rel: index_module(Path(rel), source)
                for rel, source in iter_tree_texts(
                    repo_root, TEST_ROOTS, "*.py"
                )
            }
        )

    def resolve_file(self, ref: str) -> list[str]:
        """Index keys *ref* names: the path itself, or files ending with it."""
        if ref in self.modules:
            return [ref]
        suffix = "/" + ref
        return sorted(k for k in self.modules if k.endswith(suffix))

    def under(self, directory: str) -> list[str]:
        """Index keys under *directory* (written with a trailing ``/``)."""
        return sorted(k for k in self.modules if k.startswith(directory))


@dataclass(frozen=True)
class ClauseRefs:
    """The test references one ``verification:`` clause makes.

    Attributes:
        files: Index keys of the test files the clause names.
        nodes: ``(file reference, node path)`` pairs, as written.
        dirs: Test directories the clause names.
        names: Bare ``test_<name>`` tokens, with ``*`` kept on a prefix.
    """

    files: tuple[str, ...]
    nodes: tuple[tuple[str, str], ...]
    dirs: tuple[str, ...]
    names: tuple[str, ...]


def clause_refs(text: str, index: SuiteIndex) -> ClauseRefs:
    """Read the test files, nodes, directories and names *text* names."""
    files: list[str] = []
    nodes: list[tuple[str, str]] = []
    for match in _PY_REF_RE.finditer(text):
        ref, node = match.group(1), match.group(2)
        resolved = index.resolve_file(ref)
        files.extend(k for k in resolved if k not in files)
        if node:
            nodes.append((ref, node.removeprefix("::")))
    dirs = tuple(dict.fromkeys(_DIR_REF_RE.findall(text)))
    names = tuple(
        dict.fromkeys(name + star for name, star in _NAME_RE.findall(text))
    )
    return ClauseRefs(tuple(files), tuple(nodes), dirs, names)


def _node_problem(
    spec_id: str, ref: str, node: str, index: SuiteIndex
) -> str | None:
    resolved = index.resolve_file(ref)
    if not resolved:
        return None  # a missing file is MS-15-001's finding, not this one's
    wanted = "::".join(_PARAM_RE.sub("", seg) for seg in node.split("::"))
    if any(wanted in index.modules[k].nodes for k in resolved):
        return None
    return (
        f"{spec_id}: verification names `{ref}::{node}`, but `{wanted}` is "
        f"not a test in {', '.join(resolved)} (MS-10-010). Point at the test "
        f"that exists, or write the missing test."
    )


def _matches(name: str, defined: Iterable[str]) -> bool:
    if name.endswith("*"):
        prefix = name[:-1]
        return any(d.startswith(prefix) for d in defined)
    return name in defined


def _name_problem(
    spec_id: str, name: str, scope: list[str], index: SuiteIndex
) -> str | None:
    if any(_matches(name, index.modules[k].names) for k in scope):
        return None
    elsewhere = sorted(
        k
        for k, module in index.modules.items()
        if k not in scope and _matches(name, module.names)
    )
    if elsewhere:
        where = (
            f"it is defined in {', '.join(elsewhere)}, not in the test "
            f"files or directories the clause names. Name that module"
        )
    else:
        where = "no test file defines it. Point at the test that exists"
    return (
        f"{spec_id}: verification names `{name}`, but {where}, or write the "
        f"missing test (MS-10-010)."
    )


def unresolved_test_refs(
    spec_id: str, spec: Spec, index: SuiteIndex
) -> list[str]:
    """Every test the clause of *spec* names that does not exist (MS-10-010).

    A bare name is looked up in the test files and directories the clause
    names, and in the whole test tree only when it names neither.
    """
    text = spec.verification or ""
    if not text:
        return []
    refs = clause_refs(text, index)
    problems = [
        p
        for ref, node in refs.nodes
        if (p := _node_problem(spec_id, ref, node, index)) is not None
    ]
    scope = list(refs.files)
    for directory in refs.dirs:
        scope.extend(k for k in index.under(directory) if k not in scope)
    if not scope:
        scope = list(index.modules)
    problems.extend(
        p
        for name in refs.names
        if (p := _name_problem(spec_id, name, scope, index)) is not None
    )
    return problems


def check_test_refs(
    registry: SpecRegistry, repo_root: Path, index: SuiteIndex | None = None
) -> list[str]:
    """Hard errors for every unresolved test reference in the corpus.

    *index* is the test suite of *repo_root*, when the caller built it.
    """
    if index is None:
        index = SuiteIndex.build(repo_root)
    errors: list[str] = []
    for spec_id, spec in sorted(registry.all_specs.items()):
        errors.extend(unresolved_test_refs(spec_id, spec, index))
    return errors


#: A directory under a test root, with or without a trailing slash:
#: ``test/``, ``test/demo``, ``integration_tests/x/``. Its last segment has
#: no extension, so a file (``test/fixtures/case.json``, ``run_demo.sh``) or
#: a glob (``test/pkg/test_*.py``) is not a directory; a full stop that ends
#: the sentence is not part of the path.
_TEST_DIR_RE = re.compile(
    rf"(?<![\w./-])((?:{_ROOTS_ALT})/(?:[\w.-]+/)*[\w-]*)(?![\w/*-]|\.\w)"
)
#: The basename of a module pytest collects as tests. A ``conftest.py`` or a
#: ``_helpers.py`` holds no test, so naming one names no check.
_TEST_MODULE_RE = re.compile(r"^(?:test_[\w.-]*|[\w.-]*_test)\.py$")


def _named_test_dirs(text: str) -> list[str]:
    """Test directories *text* names, in order, without repeats."""
    return list(dict.fromkeys(_TEST_DIR_RE.findall(text)))


def _names_a_test_module(text: str) -> bool:
    """Whether *text* names a test module, whether or not it exists yet.

    A module counts when pytest would collect it as tests: a ``test_*.py``
    or ``*_test.py`` basename, named bare or under a :data:`TEST_ROOTS`
    root. ``vultron/foo_test.py`` is a source file. A missing file is
    MS-15-001's finding, and a spec written before its test may suppress
    that one (``phantom_path_ref``), so existence is not read here.
    """
    return any(
        _TEST_MODULE_RE.match(ref.rsplit("/", 1)[-1])
        and ("/" not in ref or ref.split("/", 1)[0] in TEST_ROOTS)
        for ref, _node in _PY_REF_RE.findall(text)
    )


def directory_only_problem(spec_id: str, spec: Spec) -> str | None:
    """The error for a clause that names a test directory and no test module.

    Only :data:`IMPLEMENTER_KINDS` are held to this, the kinds the MS-10-011
    marker check holds. A clause that names a
    test module, or no test directory, passes. A source file, a
    ``conftest.py`` or a helper module is not a test module. Whether a named
    module exists is MS-15-001's finding, and whether it carries the marker
    is MS-10-011's.
    """
    text = spec.verification
    if spec.kind not in IMPLEMENTER_KINDS or not text:
        return None
    dirs = _named_test_dirs(text)
    if not dirs or _names_a_test_module(text):
        return None
    return (
        f"{spec_id}: kind={spec.kind.value} verification names no test "
        f"file, only {', '.join(f'`{d}`' for d in dirs)} (MS-10-043). "
        f"Name the test file that carries "
        f'@pytest.mark.spec("{spec_id}") and say what it asserts.'
    )


def check_directory_only_clauses(registry: SpecRegistry) -> list[str]:
    """Hard errors for every :func:`directory_only_problem` in the corpus."""
    return [
        problem
        for spec_id, spec in sorted(registry.all_specs.items())
        if (problem := directory_only_problem(spec_id, spec)) is not None
    ]


def named_tests_lack_marker(
    spec_id: str, spec: Spec, index: SuiteIndex
) -> bool:
    """Whether *spec* names test files and none carries its marker.

    Only ``protocol`` and ``foundation`` requirements are held to this
    (SR-05-004); a clause that names no test file that exists is not.
    """
    if spec.kind not in IMPLEMENTER_KINDS or not spec.verification:
        return False
    files = clause_refs(spec.verification, index).files
    if not files:
        return False
    return not any(spec_id in index.modules[k].marked_ids for k in files)


def unmarked_named_test_ids(repo_root: Path) -> frozenset[str]:
    """IDs whose clause names test files, none carrying the ID's marker.

    The per-item extractor behind the MS-10-011 growth guard
    (:func:`vultron.metadata.specs.growth_guard.added_since_base`): it reads
    ``specs/`` and the test roots under *repo_root*, so the same function runs
    on the working tree and on a materialized base tree.
    """
    registry = load_registry(repo_root / "specs")
    index = SuiteIndex.build(repo_root)
    return frozenset(
        spec_id
        for spec_id, spec in registry.all_specs.items()
        if named_tests_lack_marker(spec_id, spec, index)
    )


def marker_problem(spec_id: str) -> str:
    """The error ``spec-lint --changed-since`` prints for an MS-10-011 miss."""
    return (
        f"{spec_id}: no test file its verification names carries @pytest.mark."
        f'spec("{spec_id}") (MS-10-011). Mark the test that verifies it, or '
        f"name the test file that does. For behavior not built yet, use the "
        f"strict-xfail pattern in notes/spec-authoring-rules.md."
    )


def requirement_fingerprints(repo_root: Path) -> dict[str, str]:
    """Each requirement ID under *repo_root* with a dump of its record.

    The reader behind :func:`changed_requirement_ids`: two trees disagree on
    an ID exactly when some field of that requirement differs.
    """
    return registry_fingerprints(load_registry(repo_root / "specs"))


def registry_fingerprints(registry: SpecRegistry) -> dict[str, str]:
    """:func:`requirement_fingerprints` of an already-loaded *registry*."""
    return {
        spec_id: spec.model_dump_json()
        for spec_id, spec in registry.all_specs.items()
    }


def changed_requirement_ids(
    base: Mapping[str, str], head: Mapping[str, str]
) -> frozenset[str]:
    """IDs added at *head*, or whose record differs from *base*."""
    return frozenset(
        spec_id
        for spec_id, record in head.items()
        if base.get(spec_id) != record
    )


__all__ = [
    "TEST_ROOTS",
    "ClauseRefs",
    "SuiteIndex",
    "IndexedTestFile",
    "changed_requirement_ids",
    "check_directory_only_clauses",
    "check_test_refs",
    "clause_refs",
    "directory_only_problem",
    "index_module",
    "marker_problem",
    "named_tests_lack_marker",
    "registry_fingerprints",
    "requirement_fingerprints",
    "unmarked_named_test_ids",
    "unresolved_test_refs",
]
