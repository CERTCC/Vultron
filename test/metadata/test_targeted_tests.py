"""Tests for the ``targeted-tests`` local test gate.

Requirements: specs/parallel-development.yaml PAD-18-002, PAD-18-003,
PAD-18-009, PAD-18-011, PAD-18-012, PAD-18-013, PAD-18-015, PAD-18-019.
"""

import argparse
import dataclasses
import json
import shlex
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from _pytest.monkeypatch import MonkeyPatch

from test.support.git_repo import git, init_git_repo
from vultron.metadata.ontology import ONTOLOGY_GROUP
from vultron.metadata.planning import targeted_tests
from vultron.metadata.planning.heavy_lock import HEAVY_LOCK, under_heavy_lock
from vultron.metadata.planning.targeted_tests import (
    GATE_CEILING,
    GATE_MARKERS,
    GATE_SLOT_WAIT,
    NO_TEST_GATE,
    build_index,
    gate_argv,
    overlap,
    pytest_argv,
    select_tests,
    shared_infrastructure,
    widen_index,
)
from vultron.metadata.planning.targeted_tests.cli import _render_selection
from vultron.metadata.planning.targeted_tests.selection import Selection
from vultron.metadata.specs.backstop import (
    HUB_THRESHOLD,
    FileChange,
    _symbols,
    index_test_file,
    module_name,
)
from vultron.metadata.specs.backstop._model import TestFile

#: What every printed gate command starts with: the lock, then the ceiling.
#: Index into an empty on-disk cache, never the host's (#7036).
pytestmark = pytest.mark.usefixtures("empty_text_cache")

_GATE_PREFIX = under_heavy_lock(GATE_CEILING, wait=GATE_SLOT_WAIT)

SOURCE = """\
def changed_fn():
    return 1


def other_fn():
    return 2
"""


def _index(files: dict[str, str]) -> dict[Any, Any]:
    index = {}
    for path, source in files.items():
        indexed = index_test_file(path, source)
        assert indexed is not None
        index[path] = indexed
    return index


TESTS = _index(
    {
        "test/x/test_uses_changed.py": (
            "from vultron.a.mod import changed_fn\n"
        ),
        "test/x/test_uses_other.py": "from vultron.a.mod import other_fn\n",
        "test/x/test_reexport.py": "from vultron.a import changed_fn\n",
        "test/x/test_module_object.py": "from vultron.a import mod\n",
        "test/x/test_plain_import.py": "import vultron.a.mod\n",
        "test/x/test_plain_alias.py": "import vultron.a.mod as m\n",
        "test/x/test_star.py": "from vultron.a.mod import *\n",
        "test/x/test_plain_and_from.py": (
            "import vultron.a.mod\nfrom vultron.a.mod import other_fn\n"
        ),
        "test/x/test_unrelated.py": "from vultron.b import thing\n",
        "test/a/test_mod.py": "from vultron.a.mod import changed_fn\n",
        "test/architecture/test_layers.py": "import ast\n",
    }
)


def _helpers(files: dict[str, str]) -> dict[str, Any]:
    """Index test-side modules by dotted name, as :func:`build_index` does."""
    return {module_name(p): t for p, t in _index(files).items()}


def _change(
    lines: frozenset[int] | None = frozenset({1, 2}),
    path: str = "vultron/a/mod.py",
    source: str = SOURCE,
) -> FileChange:
    """A changed file; ``lines=None`` means the whole file changed."""
    return FileChange(path, source, lines)


def _select(
    paths: list[str],
    changes: list[FileChange] | list[Any],
    tests: dict[Any, Any] | dict[str, TestFile] = TESTS,
    exists: Callable[[Any], bool] = lambda p: True,
    old_source: dict[str, str] | None = None,
) -> Selection:
    history = old_source or {}
    return select_tests(paths, changes, tests, exists, history.get)


# ---------------------------------------------------------------------------
# Targeted set (PAD-18-002)
# ---------------------------------------------------------------------------


@pytest.mark.spec("PAD-18-002")
def test_selects_importers_and_mirror() -> None:
    selection = _select(["vultron/a/mod.py"], [_change()])
    assert selection.tests == [
        "test/a/test_mod.py",
        "test/x/test_module_object.py",
        "test/x/test_plain_alias.py",
        "test/x/test_plain_and_from.py",
        "test/x/test_plain_import.py",
        "test/x/test_reexport.py",
        "test/x/test_star.py",
        "test/x/test_uses_changed.py",
    ]
    assert selection.unmapped == []


@pytest.mark.spec("PAD-18-002")
def test_importer_of_an_unchanged_symbol_is_not_selected() -> None:
    selection = _select(["vultron/a/mod.py"], [_change()])
    assert "test/x/test_uses_other.py" not in selection.tests
    assert "test/x/test_unrelated.py" not in selection.tests


@pytest.mark.spec("PAD-18-002")
def test_mirror_test_selected_even_when_it_imports_nothing_changed() -> None:
    tests = _index({"test/a/test_mod.py": "import ast\n"})
    selection = _select(["vultron/a/mod.py"], [_change()], tests)
    assert selection.tests == ["test/a/test_mod.py"]


@pytest.mark.spec("PAD-18-002")
def test_set_has_no_duplicates() -> None:
    """The mirror test also imports the changed symbol; listed once."""
    test_change = _change(
        path="test/a/test_mod.py", source="", lines=frozenset({1})
    )
    arch_change = _change(
        path="test/architecture/test_layers.py", source="", lines=None
    )
    selection = _select(
        ["vultron/a/mod.py", test_change.path, arch_change.path],
        [_change(), test_change, arch_change],
    )
    assert len(selection.tests) == len(set(selection.tests))
    assert selection.tests.count("test/a/test_mod.py") == 1
    assert selection.tests.count("test/architecture/test_layers.py") == 1


#: The two directories the local gate selected whole before #6852.
WHOLE_REPO_RULE_DIRS = ("test/architecture/", "test/metadata/")


@pytest.mark.spec("PAD-18-002")
@pytest.mark.parametrize(
    ("paths", "changes"),
    [
        (["vultron/a/mod.py"], [_change()]),
        (["docs/index.md"], []),
        (["pyproject.toml"], []),
    ],
    ids=["source-change", "docs-only", "shared-config"],
)
def test_no_directory_is_selected_whole(
    paths: list[str], changes: list[FileChange]
) -> None:
    """The local set is the change's own tests; CI runs every directory.

    `test/architecture/` and `test/metadata/` hold whole-repo rules that read
    the tree, not an imported name, so the local gate no longer pays for
    them on every change (#6852). Every entry is a test file, none a
    directory.
    """
    selection = _select(paths, changes)
    assert not any(
        t.startswith(WHOLE_REPO_RULE_DIRS) for t in selection.tests
    ), selection.tests
    assert all(t.endswith(".py") for t in selection.tests), selection.tests


@pytest.mark.spec("PAD-18-002")
@pytest.mark.parametrize("directory", WHOLE_REPO_RULE_DIRS)
def test_a_changed_test_file_under_a_whole_repo_rule_dir_is_selected(
    directory: str,
) -> None:
    """A changed test file there is selected like any changed test file."""
    change = _change(
        path=f"{directory}test_rule.py", source="", lines=frozenset({1})
    )
    selection = _select([change.path], [change])
    assert selection.tests == [change.path]
    assert selection.unmapped == []


@pytest.mark.spec("PAD-18-002")
def test_changed_test_file_alone_is_selected() -> None:
    change = _change(
        path="test/x/test_unrelated.py", source="", lines=frozenset({1})
    )
    selection = _select([change.path], [change])
    assert selection.tests == ["test/x/test_unrelated.py"]
    assert selection.unmapped == []


@pytest.mark.spec("PAD-18-002")
def test_deleted_test_file_is_not_selected() -> None:
    change = _change(path="test/x/test_gone.py", source="", lines=None)
    selection = _select([change.path], [change], exists=lambda p: False)
    assert selection.tests == []
    assert selection.unmapped == []


@pytest.mark.spec("PAD-18-002")
def test_non_python_only_diff_selects_no_test() -> None:
    selection = _select(
        ["docs/index.md", "specs/x.yaml", "test/AGENTS.md"], []
    )
    assert selection.tests == []
    assert selection.unmapped == ["docs/index.md", "specs/x.yaml"]


@pytest.mark.spec("PAD-18-002")
def test_deleted_module_selects_its_importers_and_mirror() -> None:
    """A deleted module carries its old source and changes every symbol."""
    gone = _change(lines=None)
    selection = _select([gone.path], [gone])
    assert "test/x/test_uses_changed.py" in selection.tests
    assert "test/x/test_uses_other.py" in selection.tests
    assert "test/a/test_mod.py" in selection.tests


@pytest.mark.spec("PAD-18-002")
def test_unparseable_module_selects_every_importer() -> None:
    broken = _change(source="def broken(:\n", lines=frozenset({1}))
    selection = _select([broken.path], [broken])
    assert "test/x/test_uses_other.py" in selection.tests
    assert "test/x/test_unrelated.py" not in selection.tests


@pytest.mark.spec("PAD-18-002")
def test_unparseable_module_reaches_reexport_importers() -> None:
    broken = _change(source="def broken(:\n", lines=frozenset({1}))
    assert "test/x/test_reexport.py" in _select([broken.path], [broken]).tests


MODULE_WITH_IMPORTS = '''\
"""Module docstring."""

import os


def changed_fn():
    return os.sep


def other_fn():
    return 2
'''


@pytest.mark.spec("PAD-18-002")
def test_import_line_change_selects_every_importer() -> None:
    """A broken import fails every importer, not just one name's."""
    change = _change(source=MODULE_WITH_IMPORTS, lines=frozenset({3}))
    selection = _select([change.path], [change])
    assert "test/x/test_uses_other.py" in selection.tests
    assert "test/x/test_uses_changed.py" in selection.tests
    assert "test/x/test_unrelated.py" not in selection.tests


@pytest.mark.spec("PAD-18-002")
def test_docstring_change_is_not_a_module_level_change() -> None:
    change = _change(source=MODULE_WITH_IMPORTS, lines=frozenset({1}))
    assert (
        "test/x/test_uses_other.py"
        not in _select([change.path], [change]).tests
    )


@pytest.mark.spec("PAD-18-002")
def test_reexport_change_in_package_init_selects_its_importers() -> None:
    tests = _index({"test/x/test_bar.py": "from vultron.a import bar\n"})
    change = _change(
        path="vultron/a/__init__.py",
        source="from vultron.a.mod import changed_fn as bar\n",
        lines=frozenset({1}),
    )
    selection = _select([change.path], [change], tests)
    assert "test/x/test_bar.py" in selection.tests


@pytest.mark.spec("PAD-18-002")
def test_plain_import_beside_a_from_import_still_selects() -> None:
    """``import vultron.a.mod`` reaches every symbol by attribute access."""
    selection = _select(["vultron/a/mod.py"], [_change()])
    assert "test/x/test_plain_and_from.py" in selection.tests


DELETED_FN = """\
def other_fn():
    return 2
"""


@pytest.mark.spec("PAD-18-002")
def test_deleted_function_selects_its_importers() -> None:
    """A pure-deletion hunk marks only the line it followed (here line 1)."""
    change = _change(source=DELETED_FN, lines=frozenset({1}))
    selection = _select(
        [change.path], [change], old_source={change.path: SOURCE}
    )
    assert "test/x/test_uses_changed.py" in selection.tests


@pytest.mark.spec("PAD-18-002")
def test_renamed_function_selects_importers_of_the_old_name() -> None:
    renamed = SOURCE.replace("def changed_fn", "def fresh_fn")
    change = _change(source=renamed, lines=frozenset({1}))
    selection = _select(
        [change.path], [change], old_source={change.path: SOURCE}
    )
    assert "test/x/test_uses_changed.py" in selection.tests


@pytest.mark.spec("PAD-18-002")
def test_removed_reexport_selects_its_importers() -> None:
    tests = _index({"test/x/test_bar.py": "from vultron.a import bar\n"})
    old = '"""Package."""\nfrom vultron.a.mod import changed_fn as bar\n'
    change = _change(
        path="vultron/a/__init__.py",
        source='"""Package."""\n',
        lines=frozenset({1}),
    )
    selection = _select(
        [change.path], [change], tests, old_source={change.path: old}
    )
    assert "test/x/test_bar.py" in selection.tests


@pytest.mark.spec("PAD-18-002")
def test_unchanged_history_adds_nothing() -> None:
    """The old-side comparison widens only by what actually differs."""
    selection = _select(
        ["vultron/a/mod.py"],
        [_change()],
        old_source={"vultron/a/mod.py": SOURCE},
    )
    assert "test/x/test_uses_other.py" not in selection.tests


@pytest.mark.spec("PAD-18-002")
def test_package_init_change_selects_submodule_importers() -> None:
    """Importing ``vultron.a.mod.sub`` runs ``vultron/a/mod/__init__.py``."""
    tests = _index(
        {
            "test/x/test_sub_from.py": "from vultron.a.mod.sub import X\n",
            "test/x/test_sub_plain.py": "import vultron.a.mod.sub\n",
            "test/x/test_sibling.py": "from vultron.a.other import Y\n",
        }
    )
    change = _change(
        path="vultron/a/mod/__init__.py",
        source="import os\n",
        lines=frozenset({1}),
    )
    selection = _select([change.path], [change], tests)
    assert selection.tests == [
        "test/x/test_sub_from.py",
        "test/x/test_sub_plain.py",
    ]


@pytest.mark.spec("PAD-18-002")
def test_changed_test_module_selects_the_tests_importing_it() -> None:
    tests = _index(
        {
            "test/x/test_base.py": "import ast\n",
            "test/x/test_derived.py": "from test.x.test_base import Case\n",
        }
    )
    change = _change(path="test/x/test_base.py", source="", lines=None)
    selection = _select([change.path], [change], tests)
    assert selection.tests == [
        "test/x/test_base.py",
        "test/x/test_derived.py",
    ]


@pytest.mark.spec("PAD-18-002")
def test_architecture_helper_selects_importers_outside_the_directory() -> None:
    tests = _index(
        {"test/y/test_corpus_user.py": "import test.architecture._corpus\n"}
    )
    change = _change(
        path="test/architecture/_corpus.py", source="", lines=None
    )
    selection = _select([change.path], [change], tests)
    assert selection.tests == [
        "test/y/test_corpus_user.py",
    ]


@pytest.mark.spec("PAD-18-002")
def test_widened_index_follows_helpers_transitively() -> None:
    """A test reaching ``vultron`` only through helpers is still selected."""
    tests = _index(
        {"test/x/test_via.py": "from test.support.outer import f\n"}
    )
    helpers = _helpers(
        {
            "test/support/outer.py": "from test.support.inner import g\n",
            "test/support/inner.py": "from vultron.a.mod import changed_fn\n",
        }
    )
    widened = widen_index(tests, helpers)
    selection = _select(["vultron/a/mod.py"], [_change()], widened)
    assert "test/x/test_via.py" in selection.tests
    assert "test.support.inner" in widened["test/x/test_via.py"].test_imports


@pytest.mark.spec("PAD-18-002")
def test_widen_index_survives_an_import_cycle() -> None:
    tests = _index({"test/x/test_c.py": "import test.support.a\n"})
    helpers = _helpers(
        {
            "test/support/a.py": "import test.support.b\n",
            "test/support/b.py": (
                "import test.support.a\nfrom vultron.a.mod import changed_fn\n"
            ),
        }
    )
    widened = widen_index(tests, helpers)
    assert ("vultron.a.mod", "changed_fn") in widened["test/x/test_c.py"].names


@pytest.mark.spec("PAD-18-002")
def test_build_index_reads_helpers_from_disk(tmp_path: Path) -> None:
    (tmp_path / "test" / "support").mkdir(parents=True)
    (tmp_path / "test" / "support" / "ledger.py").write_text(
        "from vultron.a.mod import changed_fn\n"
    )
    (tmp_path / "test" / "test_uses_ledger.py").write_text(
        "from test.support.ledger import changed_fn\n"
    )
    index = build_index(tmp_path)
    assert list(index) == ["test/test_uses_ledger.py"]
    selection = _select(["vultron/a/mod.py"], [_change()], index)
    assert selection.tests == ["test/test_uses_ledger.py"]


def test_build_index_of_some_paths_matches_the_whole_index(
    tmp_path: Path,
) -> None:
    """Indexing named files reads only the helpers they reach, and gives
    each the entry the whole index gives it (#6855)."""
    files = {
        "test/support/__init__.py": "",
        "test/support/outer.py": "from test.support.inner import g\n",
        "test/support/inner.py": "from vultron.a.mod import changed_fn\n",
        "test/support/unreached.py": "this does not parse (\n",
        "test/pkg/__init__.py": "from vultron.b import h\n",
        "test/x/test_via.py": (
            "from test.support.outer import f\nimport test.pkg\n"
        ),
        "test/x/test_other.py": "from vultron.c import k\n",
        "test/x/test_broken.py": "def (\n",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    whole = build_index(tmp_path)
    some = build_index(
        tmp_path, ["test/x/test_via.py", "test/x/test_broken.py"]
    )
    assert list(some) == ["test/x/test_via.py"]
    assert some["test/x/test_via.py"] == whole["test/x/test_via.py"]
    assert {"test.support.inner", "test.pkg"} <= some[
        "test/x/test_via.py"
    ].test_imports


@pytest.mark.spec("PAD-18-002")
def test_hub_threshold_does_not_demote_importers() -> None:
    """Selection needs every importer; spec-backstop's hub cut is precision."""
    count = HUB_THRESHOLD + 5
    tests = _index(
        {
            f"test/h/test_{i}.py": "from vultron.a.mod import changed_fn\n"
            for i in range(count)
        }
    )
    selection = _select(["vultron/a/mod.py"], [_change()], tests)
    assert len(selection.tests) == count


@pytest.mark.spec("PAD-18-002")
def test_module_nothing_tests_is_unmapped() -> None:
    change = _change(path="vultron/z.py", lines=None)
    selection = _select([change.path], [change], tests={})
    assert selection.tests == []
    assert selection.unmapped == ["vultron/z.py"]


# ---------------------------------------------------------------------------
# No escalation (PAD-18-003, PAD-18-012)
# ---------------------------------------------------------------------------

#: One path per arm of :func:`shared_infrastructure`, with the reason that
#: arm gives. A disjunction is only constrained by a control on the arm that
#: fires, so each arm is named here with its own expected answer: five
#: `conftest.py` paths would leave the other three arms unread (#6097).
SHARED_INFRASTRUCTURE_PATHS = [
    ("conftest.py", "conftest.py (shared test fixtures)"),
    ("test/conftest.py", "conftest.py (shared test fixtures)"),
    ("test/core/behaviors/conftest.py", "conftest.py (shared test fixtures)"),
    ("pyproject.toml", "test configuration or dependencies"),
    ("uv.lock", "test configuration or dependencies"),
    ("vultron/__init__.py", "package root (runs on every import)"),
    (
        "test/support/case_owner.py",
        "test support file (fixture, factory, helper, or data)",
    ),
    (
        "test/core/behaviors/case/nodes/revision_relay_fixtures.py",
        "test support file (fixture, factory, helper, or data)",
    ),
    (
        "test/adapters/driven/golden/wire_render_core_vocab.json",
        "test support file (fixture, factory, helper, or data)",
    ),
]

#: One path under each layer PAD-18-003 escalated on before ADR-0143.
INTEGRATION_BEARING_PATHS = [
    "vultron/demo/cli/__init__.py",
    "integration_tests/demo/run.sh",
    "vultron/adapters/driving/fastapi/main.py",
    "vultron/core/behaviors/bridge/bt_bridge.py",
    "vultron/core/use_cases/received/case.py",
    "vultron/wire/as2/extractor/__init__.py",
]


def _every_selection_shape() -> list[tuple[str, Selection]]:
    """One selection per shape a local gate is derived from (PAD-18-011).

    The marker lives in the shared :data:`PYTEST_BASE`, so one case would
    red on its removal — but the requirement is stated over *every* local
    gate, and a reader of the verification should find each gate's shape
    here rather than trust that one stands for all.
    """
    shapes = [
        ("ordinary branch diff", _select(["vultron/a/mod.py"], [_change()])),
        # A diff that maps to no test has no pytest command at all: see
        # `test_cli_an_empty_selection_prints_a_command_that_runs_no_test`.
        # The conflict-merge gate, derived the same way (PAD-18-015).
        (
            "conflict merge",
            select_tests(
                ["vultron/a/mod.py"],
                [_change(None)],
                TESTS,
                lambda _p: True,
            ),
        ),
    ]
    shapes += [
        (
            f"shared infrastructure: {path}",
            _select(["vultron/a/mod.py", path], [_change()]),
        )
        for path, _ in SHARED_INFRASTRUCTURE_PATHS
    ]
    return shapes


#: Computed once: the decorator below reads both halves of each pair.
_SELECTION_SHAPES: list[tuple[str, Selection]] = _every_selection_shape()


@pytest.mark.spec("PAD-18-011")
def test_the_selection_shape_list_is_not_empty() -> None:
    """Unparametrized, so it still runs when the list is empty (#5535).

    `test_pytest_argv_enables_the_integration_marker` is parametrized over
    this list. An empty list collects no cases, and a run with no cases is
    a pass — so PAD-18-011's "every selection" claim would be verified by
    nothing. The one shape that must always be present is the ordinary
    diff; the shared-infrastructure shapes come from
    `SHARED_INFRASTRUCTURE_PATHS`, which has its own non-emptiness check.
    """
    assert _SELECTION_SHAPES, "no selection shapes to check the marker on"
    assert any("ordinary" in name for name, _ in _SELECTION_SHAPES), (
        "the ordinary-diff shape is gone, so the marker is checked only on "
        f"edge cases: {[name for name, _ in _SELECTION_SHAPES]}"
    )


@pytest.mark.spec("PAD-18-011")
@pytest.mark.parametrize(
    "selection",
    [s for _, s in _SELECTION_SHAPES],
    ids=[name for name, _ in _SELECTION_SHAPES],
)
def test_pytest_argv_enables_the_integration_marker(
    selection: Selection,
) -> None:
    argv = pytest_argv(selection)
    prefix = len(_GATE_PREFIX)
    assert argv[prefix : prefix + 5] == [
        *("uv", "run", "--group", ONTOLOGY_GROUP, "pytest")
    ]
    marker = argv.index("-m")
    assert argv[marker + 1] == GATE_MARKERS == "not ci_only"
    assert argv[-len(selection.tests) :] == selection.tests


@pytest.mark.spec("PAD-18-003")
def test_an_empty_selection_has_no_gate_command() -> None:
    """A path-free command runs the whole suite, so there is no command.

    :func:`gate_argv` meets the empty selection a diff that maps to no test
    yields, and prints :data:`NO_TEST_GATE` instead; the refusal stays here
    because the invariant belongs to the function that would break it.
    """
    with pytest.raises(ValueError, match="runs the whole suite"):
        pytest_argv(Selection())


@pytest.mark.spec("PAD-18-003")
@pytest.mark.parametrize(
    ("flags", "expected"),
    [({}, ""), ({"paths": ["x"]}, "")],
    ids=["file-list", "paths"],
)
def test_a_rendering_that_prints_no_command_does_not_derive_one(
    flags: dict, expected: str
) -> None:
    """The renderings that print no `pytest` command never build one.

    `pytest_argv` raises on a selection naming no test. Deriving it ahead of
    the output branches meant that raise reached the file-list and `--paths`
    renderings as a traceback, instead of this CLI's documented exit status.
    """
    args = argparse.Namespace(json=False, pytest=False, **flags)
    assert _render_selection(Selection(), args) == expected


@pytest.mark.spec("PAD-18-002", "PAD-18-003")
def test_an_empty_selection_gates_with_a_command_that_runs_no_test() -> None:
    """No test maps to the diff: the gate runs nothing, never the suite."""
    argv = gate_argv(Selection())
    assert argv == list(NO_TEST_GATE)
    assert "pytest" not in argv


@pytest.mark.spec("PAD-18-002")
def test_a_non_empty_selection_gates_with_its_pytest_command() -> None:
    """The control: a selection naming a test gets the pytest command."""
    selection = Selection(tests=["test/a/test_mod.py"])
    assert gate_argv(selection) == pytest_argv(selection)


@pytest.mark.spec("PAD-18-002", "PAD-18-003")
def test_the_renderings_that_print_a_command_print_the_no_test_one() -> None:
    """`--pytest` and `--json` print :data:`NO_TEST_GATE` for an empty set."""
    pytest_args = argparse.Namespace(json=False, pytest=True)
    json_args = argparse.Namespace(json=True, pytest=False)
    rendered = _render_selection(Selection(), pytest_args)
    assert shlex.split(rendered) == list(NO_TEST_GATE)
    data = json.loads(_render_selection(Selection(), json_args))
    assert data["tests"] == []
    assert data["pytest"] == list(NO_TEST_GATE)


@pytest.mark.spec("PAD-18-012")
@pytest.mark.parametrize(("path", "reason"), SHARED_INFRASTRUCTURE_PATHS)
def test_shared_infrastructure_is_reported_with_its_reason(
    path: str, reason: str
) -> None:
    """Each arm of the classifier answers with its own reason."""
    found = shared_infrastructure(path)
    assert found is not None, path
    assert found.reason == reason


@pytest.mark.spec("PAD-18-003", "PAD-18-012")
@pytest.mark.parametrize("path", [p for p, _ in SHARED_INFRASTRUCTURE_PATHS])
def test_shared_infrastructure_still_gets_the_selectable_set(
    path: str,
) -> None:
    """It reports the path and runs what it can select, never the suite."""
    selection = _select(["vultron/a/mod.py", path], [_change()])
    assert [u.path for u in selection.unbounded] == [path]
    assert "test/x/test_uses_changed.py" in selection.tests
    # Reported once, under `unbounded`, not a second time as unmapped.
    assert path not in selection.unmapped


@pytest.mark.spec("PAD-18-003")
@pytest.mark.parametrize("path", [p for p, _ in SHARED_INFRASTRUCTURE_PATHS])
def test_no_path_makes_the_gate_command_run_the_whole_suite(path: str) -> None:
    """The command always carries paths, so it never ends at its `-m` value."""
    selection = _select(["vultron/a/mod.py", path], [_change()])
    argv = pytest_argv(selection)
    assert argv[-len(selection.tests) :] == selection.tests
    assert argv[-1] != GATE_MARKERS


@pytest.mark.spec("PAD-18-012")
@pytest.mark.parametrize("path", INTEGRATION_BEARING_PATHS)
def test_integration_bearing_path_is_gated_by_its_importers(path: str) -> None:
    """ADR-0143: the layer's importers gate it; CI runs the rest."""
    selection = _select(["vultron/a/mod.py", path], [_change()])
    assert "test/x/test_uses_changed.py" in selection.tests


@pytest.mark.spec("PAD-18-012")
def test_integration_bearing_change_selects_its_importers() -> None:
    path = "vultron/core/behaviors/a/mod.py"
    tests = _index(
        {
            "test/x/test_tree.py": (
                "from vultron.core.behaviors.a.mod import f\n"
            ),
            "test/x/test_unrelated.py": "from vultron.b import thing\n",
        }
    )
    selection = _select([path], [_change(None, path)], tests)
    assert selection.tests == ["test/x/test_tree.py"]
    assert pytest_argv(selection)[-1:] == selection.tests


@pytest.mark.spec("PAD-18-002", "PAD-18-012")
@pytest.mark.parametrize(
    "path",
    [
        "test/architecture/_corpus.py",
        "test/metadata/specs/_helpers.py",
        "test/architecture/conftest.py",
        "test/metadata/conftest.py",
    ],
)
def test_support_file_under_a_whole_repo_rule_dir_is_reported(
    path: str,
) -> None:
    """No directory is selected whole, so none bounds its own support files.

    Before #6852 these were exempt, because their directory always ran. Now
    they are shared test infrastructure like any other: reported once, and
    CI's full run covers what reaches them.
    """
    selection = _select([path], [])
    assert selection.tests == []
    assert [u.path for u in selection.unbounded] == [path]
    assert selection.unmapped == []


@pytest.mark.spec("PAD-18-012")
@pytest.mark.parametrize(
    "path",
    [
        "vultron/core/models/case.py",
        "vultron/wire/as2/extractor.py",
        "test/core/test_x.py",
        "test/architecture/test_layers.py",
        "test/metadata/test_rule.py",
        *INTEGRATION_BEARING_PATHS,
        "test/AGENTS.md",
        "docs/index.md",
        "specs/parallel-development.yaml",
    ],
)
def test_ordinary_paths_are_not_shared_infrastructure(path: str) -> None:
    assert shared_infrastructure(path) is None


@pytest.mark.spec("TB-14-005")
@pytest.mark.parametrize("changed", [["vultron/a/mod.py"], ["uv.lock"]])
def test_pytest_argv_runs_under_the_wall_clock_ceiling(
    changed: list[str],
) -> None:
    """A hung gate run ends with ``timeout``'s 124, not never (#4809).

    The heavy-check slot wrapper comes first, so a run waiting behind another
    worktree's suite is not charged its wait (#5947).
    """
    argv = pytest_argv(_select(changed, [_change()]))
    assert argv[: len(_GATE_PREFIX)] == list(_GATE_PREFIX)


@pytest.mark.spec("PAD-18-036")
@pytest.mark.parametrize("changed", [["vultron/a/mod.py"], ["uv.lock"]])
def test_pytest_argv_bounds_the_slot_wait_and_not_the_run(
    changed: list[str],
) -> None:
    """The gate gives up on a busy host after :data:`GATE_SLOT_WAIT` (#7176).

    The limit is the wrapper's ``--wait``, before the ceiling, so it bounds
    the wait alone: a run that got its slot is ended only by the ceiling.
    """
    argv = pytest_argv(_select(changed, [_change()]))
    after_lock = argv[len(HEAVY_LOCK) :]
    assert after_lock[:3] == ["--wait", str(GATE_SLOT_WAIT), "--"]
    assert after_lock[3 : 3 + len(GATE_CEILING)] == list(GATE_CEILING)


#: The skill files that tell an agent what the gate's slot wait is, and what
#: to do when it runs out.
_SLOT_WAIT_DOCS = (
    ".agents/skills/run-tests/SKILL.md",
    ".agents/skills/create-pr/SKILL.md",
    ".agents/skills/build/SKILL.md",
)


@pytest.mark.spec("PAD-18-036")
@pytest.mark.parametrize("rel_path", _SLOT_WAIT_DOCS)
def test_the_skills_state_the_gate_slot_wait_it_has(rel_path: str) -> None:
    # The skills write the wait out; a changed GATE_SLOT_WAIT must not leave
    # them naming the old one.
    text = (Path(__file__).parents[2] / rel_path).read_text(encoding="utf-8")
    assert f"{GATE_SLOT_WAIT} s" in text
    assert "run-heavy: gave up after" in text


@pytest.mark.spec("PAD-18-036")
@pytest.mark.parametrize(
    "rel_path",
    [
        ".agents/skills/run-tests/SKILL.md",
        "docs/developer/how-to/run-tests.md",
    ],
)
def test_the_gave_up_line_shown_carries_the_gate_slot_wait(
    rel_path: str,
) -> None:
    text = (Path(__file__).parents[2] / rel_path).read_text(encoding="utf-8")
    assert f"run-heavy: gave up after {GATE_SLOT_WAIT}s" in text


# ---------------------------------------------------------------------------
# Conflict-merge gate (PAD-18-015)
# ---------------------------------------------------------------------------


@pytest.mark.spec("PAD-18-015")
@pytest.mark.parametrize("path", [p for p, _ in SHARED_INFRASTRUCTURE_PATHS])
def test_conflict_gate_runs_no_suite_for_shared_infrastructure(
    path: str,
) -> None:
    """A conflicted shared file is reported; the gate stays a file list."""
    selection = select_tests([path], [], TESTS, lambda p: True)
    assert [u.path for u in selection.unbounded] == [path]
    assert selection.tests == []
    assert gate_argv(selection) == list(NO_TEST_GATE)


@pytest.mark.spec("PAD-18-015")
def test_conflict_gate_selects_importers_of_an_integration_path() -> None:
    path = "vultron/adapters/a/mod.py"
    tests = _index(
        {
            "test/x/test_adapter.py": "from vultron.adapters.a.mod import f\n",
            "test/x/test_unrelated.py": "from vultron.b import thing\n",
        }
    )
    selection = select_tests(
        [path],
        [_change(None, path)],
        tests,
        lambda p: True,
    )
    assert selection.tests == ["test/x/test_adapter.py"]


# ---------------------------------------------------------------------------
# Overlap (PAD-18-009)
# ---------------------------------------------------------------------------


@pytest.mark.spec("PAD-18-009", "PAD-18-019")
def test_overlap_is_the_intersection() -> None:
    assert overlap(["a", "b", "c"], ["c", "d", "a"]) == ["a", "c"]
    assert overlap(["a"], ["b"]) == []


# ---------------------------------------------------------------------------
# CLI against a real git repository
# ---------------------------------------------------------------------------


@pytest.fixture
def git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    (tmp_path / "vultron" / "a").mkdir(parents=True)
    (tmp_path / "vultron" / "a" / "mod.py").write_text(SOURCE)
    (tmp_path / "test" / "a").mkdir(parents=True)
    (tmp_path / "test" / "architecture").mkdir()
    (tmp_path / "test" / "a" / "test_mod.py").write_text(
        "from vultron.a.mod import changed_fn\n"
    )
    (tmp_path / "test" / "a" / "test_other.py").write_text(
        "from vultron.a.mod import other_fn\n"
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.md").write_text("# x\n")
    init_git_repo(tmp_path, monkeypatch)
    git(tmp_path, "checkout", "-q", "-b", "feature")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _main(monkeypatch: MonkeyPatch, *argv: str) -> int:
    monkeypatch.setattr(sys, "argv", ["targeted-tests", *argv])
    return targeted_tests.main()


def _edit(path: Path, old: str, new: str) -> None:
    path.write_text(path.read_text().replace(old, new))


@pytest.mark.spec("PAD-18-002")
def test_cli_lists_targeted_set(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _edit(git_repo / "vultron" / "a" / "mod.py", "return 1", "return 3")
    assert _main(monkeypatch, "--base", "main") == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["test/a/test_mod.py"]


@pytest.mark.spec("PAD-18-002", "PAD-18-003")
def test_cli_an_empty_selection_prints_a_command_that_runs_no_test(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The printed command is what the gate one-liner evals: it exits 0."""
    (git_repo / "docs" / "index.md").write_text("# y\n")
    assert _main(monkeypatch, "--base", "main", "--pytest") == 0
    printed = capsys.readouterr().out.strip()
    assert shlex.split(printed) == list(NO_TEST_GATE)
    ran = subprocess.run(
        ["bash", "-c", printed], capture_output=True, text=True, check=False
    )
    assert ran.returncode == 0
    assert "runs no test" in ran.stdout


@pytest.mark.spec("PAD-18-013")
def test_cli_add_turns_an_empty_selection_into_a_pytest_gate(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A CI failure's file joins the set before the command is printed.

    Appended to the printed command instead, it would follow the `echo` of
    an empty selection and be printed, not run.
    """
    (git_repo / "docs" / "index.md").write_text("# y\n")
    added = "test/a/test_other.py"
    assert (
        _main(monkeypatch, "--base", "main", "--pytest", "--add", added) == 0
    )
    argv = shlex.split(capsys.readouterr().out)
    assert argv[argv.index("-m") + 1 :] == [GATE_MARKERS, added]
    assert "pytest" in argv
    assert argv[: len(_GATE_PREFIX)] == list(_GATE_PREFIX), (
        "a gate made non-empty by --add runs under the ceiling (TB-14-005)"
    )


@pytest.mark.spec("PAD-18-013")
def test_cli_add_reaches_both_json_keys(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (git_repo / "docs" / "index.md").write_text("# y\n")
    added = "test/a/test_other.py"
    assert _main(monkeypatch, "--base", "main", "--json", "--add", added) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["tests"] == [added]
    assert data["pytest"][-1] == added
    assert "pytest" in data["pytest"]


@pytest.mark.spec("PAD-18-013", "PAD-18-015")
def test_cli_add_joins_a_paths_gate(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    added = "test/a/test_other.py"
    assert _main(monkeypatch, "--paths", "docs/index.md", "--add", added) == 0
    assert capsys.readouterr().out.splitlines() == [added]


@pytest.mark.spec("PAD-18-013")
def test_cli_add_given_one_file_twice_lists_it_once(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (git_repo / "docs" / "index.md").write_text("# y\n")
    added = "test/a/test_other.py"
    assert _main(monkeypatch, "--base", "main", "--add", added, added) == 0
    assert capsys.readouterr().out.splitlines() == [added]


@pytest.mark.spec("PAD-18-013")
def test_cli_add_does_not_repeat_a_selected_file(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _edit(git_repo / "vultron" / "a" / "mod.py", "return 1", "return 3")
    assert (
        _main(monkeypatch, "--base", "main", "--add", "test/a/test_mod.py")
        == 0
    )
    assert capsys.readouterr().out.splitlines() == ["test/a/test_mod.py"]


@pytest.mark.spec("PAD-18-013")
def test_cli_add_with_overlap_is_a_usage_error(
    git_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, "--overlap", "--add", "test/a/test_mod.py")
    assert exc.value.code == 2


@pytest.mark.spec("PAD-18-002")
def test_cli_non_python_diff_names_unmapped(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (git_repo / "docs" / "index.md").write_text("# y\n")
    assert _main(monkeypatch, "--base", "main") == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == []
    assert "no test maps to: docs/index.md" in captured.err


@pytest.mark.spec("PAD-18-002")
def test_cli_deleted_module(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git(git_repo, "rm", "-q", "vultron/a/mod.py")
    git(git_repo, "commit", "-q", "-m", "delete")
    assert _main(monkeypatch, "--base", "main") == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "test/a/test_mod.py",
        "test/a/test_other.py",
    ]


@pytest.mark.spec("PAD-18-002")
def test_cli_changed_test_file_only(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _edit(git_repo / "test" / "a" / "test_other.py", "other_fn", "other_fn\n")
    assert _main(monkeypatch, "--base", "main") == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["test/a/test_other.py"]


@pytest.mark.spec("PAD-18-002")
def test_cli_deleted_function_selects_its_importers(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Read from the merge base: the diff alone names no changed symbol."""
    _edit(
        git_repo / "vultron" / "a" / "mod.py",
        "\n\ndef other_fn():\n    return 2\n",
        "",
    )
    git(git_repo, "commit", "-q", "-am", "drop other_fn")
    assert _main(monkeypatch, "--base", "main") == 0
    out = capsys.readouterr().out.splitlines()
    # test_mod.py is the mirror test; test_other.py imported the deleted name.
    assert out == [
        "test/a/test_mod.py",
        "test/a/test_other.py",
    ]


@pytest.mark.spec("PAD-18-002")
def test_cli_untracked_module_and_test_count(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (git_repo / "vultron" / "a" / "fresh.py").write_text("def f(): pass\n")
    (git_repo / "test" / "a" / "test_fresh.py").write_text(
        "from vultron.a.fresh import f\n"
    )
    assert _main(monkeypatch, "--base", "main") == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["test/a/test_fresh.py"]


@pytest.mark.spec("PAD-18-002")
def test_cli_renamed_module_selects_importers_of_the_old_path(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git(git_repo, "mv", "vultron/a/mod.py", "vultron/a/renamed.py")
    git(git_repo, "commit", "-q", "-m", "rename")
    assert _main(monkeypatch, "--base", "main", "--json") == 0
    data = json.loads(capsys.readouterr().out)
    assert data["tests"] == [
        "test/a/test_mod.py",
        "test/a/test_other.py",
    ]
    assert data["unmapped"] == ["vultron/a/renamed.py"]


@pytest.mark.spec("PAD-18-002")
def test_cli_pytest_line_is_runnable(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _edit(git_repo / "vultron" / "a" / "mod.py", "return 1", "return 3")
    assert _main(monkeypatch, "--base", "main", "--pytest") == 0
    argv = shlex.split(capsys.readouterr().out)
    assert argv[argv.index("-m") + 1] == GATE_MARKERS
    assert argv[-1:] == ["test/a/test_mod.py"]


@pytest.mark.spec("PAD-18-003", "PAD-18-012")
def test_cli_prints_the_selectable_set_for_shared_infrastructure(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A `conftest.py` change prints a file list, never the word `full`."""
    (git_repo / "test" / "conftest.py").write_text("import pytest\n")
    assert _main(monkeypatch, "--base", "main") == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == []
    assert "no targeted set bounds test/conftest.py" in captured.err


@pytest.mark.spec("PAD-18-003", "PAD-18-012")
def test_cli_gate_is_keyed_on_the_branch_diff(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A fix commit on top of a conftest.py change is gated by both."""
    (git_repo / "test" / "conftest.py").write_text("import pytest\n")
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-q", "-m", "conftest")
    _edit(git_repo / "vultron" / "a" / "mod.py", "return 1", "return 3")
    git(git_repo, "commit", "-q", "-am", "fix")
    assert _main(monkeypatch, "--base", "main", "--json") == 0
    data = json.loads(capsys.readouterr().out)
    assert [u["path"] for u in data["unbounded"]] == ["test/conftest.py"]
    assert data["tests"] == ["test/a/test_mod.py"]
    assert data["pytest"][-len(data["tests"]) :] == data["tests"]


@pytest.mark.spec("PAD-18-003", "PAD-18-012")
def test_cli_pytest_for_shared_config_alone_runs_no_test(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`pyproject.toml` alone selects no test, and never the whole suite."""
    _edit(git_repo / "pyproject.toml", "name='x'", "name='y'")
    assert _main(monkeypatch, "--base", "main", "--pytest") == 0
    captured = capsys.readouterr()
    assert shlex.split(captured.out) == list(NO_TEST_GATE)
    assert "pyproject.toml" in captured.err


@pytest.mark.spec("PAD-18-009", "PAD-18-019")
def test_cli_overlap_exits_1_on_shared_file(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _edit(git_repo / "vultron" / "a" / "mod.py", "return 1", "return 3")
    git(git_repo, "commit", "-q", "-am", "branch edit")
    git(git_repo, "checkout", "-q", "main")
    _edit(git_repo / "vultron" / "a" / "mod.py", "return 2", "return 4")
    (git_repo / "docs" / "index.md").write_text("# main\n")
    git(git_repo, "commit", "-q", "-am", "main edit")
    git(git_repo, "checkout", "-q", "feature")
    assert _main(monkeypatch, "--base", "main", "--overlap") == 1
    captured = capsys.readouterr()
    assert captured.out.splitlines() == ["vultron/a/mod.py"]
    assert "1 file(s) changed on both main" in captured.err


@pytest.mark.spec("PAD-18-009", "PAD-18-019")
def test_cli_overlap_exits_0_when_disjoint(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _edit(git_repo / "vultron" / "a" / "mod.py", "return 1", "return 3")
    git(git_repo, "commit", "-q", "-am", "branch edit")
    git(git_repo, "checkout", "-q", "main")
    (git_repo / "docs" / "index.md").write_text("# main\n")
    git(git_repo, "commit", "-q", "-am", "main edit")
    git(git_repo, "checkout", "-q", "feature")
    assert _main(monkeypatch, "--base", "main", "--overlap", "--json") == 0
    data = json.loads(capsys.readouterr().out)
    assert data["overlap"] == []
    assert data["base"] == "main"


@pytest.mark.spec("PAD-18-002")
def test_cli_bad_base_exits_2(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _main(monkeypatch, "--base", "no-such-ref") == 2
    assert "no-such-ref" in capsys.readouterr().err


@pytest.mark.spec("PAD-18-009", "PAD-18-019")
def test_cli_pytest_with_overlap_is_a_usage_error(
    git_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, "--overlap", "--pytest")
    assert exc.value.code == 2


@pytest.mark.spec("PAD-18-015")
def test_cli_paths_selects_every_importer_of_a_conflicted_file(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A conflicted file counts as wholly changed: both sides edited it."""
    assert _main(monkeypatch, "--paths", "vultron/a/mod.py") == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "test/a/test_mod.py",
        "test/a/test_other.py",
    ]


@pytest.mark.spec("PAD-18-015")
def test_cli_paths_ignores_the_branch_diff(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Only the named files count, not the rest of the branch."""
    (git_repo / "test" / "conftest.py").write_text("import pytest\n")
    assert _main(monkeypatch, "--paths", "docs/index.md") == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == []
    assert "docs/index.md" in captured.err


@pytest.mark.spec("PAD-18-015")
def test_cli_paths_runs_no_suite_for_shared_configuration(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A conflicted `pyproject.toml` alone selects no test, never the suite."""
    assert _main(monkeypatch, "--paths", "pyproject.toml", "--pytest") == 0
    captured = capsys.readouterr()
    assert shlex.split(captured.out) == list(NO_TEST_GATE)
    assert "pyproject.toml" in captured.err


@pytest.mark.spec("PAD-18-015")
def test_cli_paths_gates_an_integration_path_by_its_importers(
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    adapter = git_repo / "vultron" / "adapters"
    adapter.mkdir()
    (adapter / "port.py").write_text("def f():\n    return 1\n")
    (git_repo / "test" / "a" / "test_port.py").write_text(
        "from vultron.adapters.port import f\n"
    )
    assert (
        _main(monkeypatch, "--paths", "vultron/adapters/port.py", "--json")
        == 0
    )
    data = json.loads(capsys.readouterr().out)
    assert data["unbounded"] == []
    assert data["tests"] == ["test/a/test_port.py"]
    assert data["pytest"][-1:] == ["test/a/test_port.py"]


@pytest.mark.spec("PAD-18-015")
def test_cli_paths_outside_the_repository_exits_2(
    git_repo: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    outside = tmp_path_factory.mktemp("elsewhere") / "x.py"
    outside.write_text("x = 1\n")
    assert _main(monkeypatch, "--paths", str(outside)) == 2
    assert "outside" in capsys.readouterr().err


@pytest.mark.spec("PAD-18-015")
def test_cli_paths_with_overlap_is_a_usage_error(
    git_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, "--overlap", "--paths", "vultron/a/mod.py")
    assert exc.value.code == 2


# --- The index of a test file is kept on disk (#7036) -----------------------


_INDEXED_SOURCE = (
    "import vultron.a.mod\n"
    "from vultron.b import f, g\n"
    "from test.support import helper\n"
    "import pytest\n\n\n"
    "@pytest.mark.spec('PAD-18-026')\n"
    "def test_x() -> None:\n    pass\n"
)


def test_a_cached_index_entry_reads_back_as_the_parse(
    empty_text_cache: Path, monkeypatch: MonkeyPatch
) -> None:
    """The second read comes from disk, and is the first read at its path."""
    first = index_test_file("test/test_one.py", _INDEXED_SOURCE)
    assert first is not None
    assert first.spec_ids == {"PAD-18-026"}
    assert ("vultron.b", "g") in first.names
    assert any(empty_text_cache.rglob("*")), "nothing was kept on disk"

    def refuse(source: str) -> None:
        raise AssertionError("parsed again despite a cache entry")

    monkeypatch.setattr(_symbols, "_index_source", refuse)
    again = index_test_file("test/test_two.py", _INDEXED_SOURCE)

    assert again is not None
    assert again.path == "test/test_two.py"
    assert dataclasses.replace(again, path=first.path) == first


def test_a_file_that_does_not_parse_indexes_as_none_from_the_cache_too(
    empty_text_cache: Path, monkeypatch: MonkeyPatch
) -> None:
    assert index_test_file("test/test_bad.py", "def (:\n") is None

    def refuse(source: str) -> None:
        raise AssertionError("parsed again despite a cache entry")

    monkeypatch.setattr(_symbols, "_index_source", refuse)
    assert index_test_file("test/test_bad.py", "def (:\n") is None
