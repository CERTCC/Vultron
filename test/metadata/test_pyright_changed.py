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
"""``pyright-changed`` checks the changed files and their test importers.

The local linter step runs pyright on what the change touches, the changed
files and the test files importing them, and CI runs it on the whole project
(PAD-18-026, PAD-18-027). The file selection is the part that can go wrong
silently: a file left out is a type error first seen in CI, and a file
outside pyright's configured scope is one CI never checks.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from test.metadata._git_repo import commit_all, commit_base, git
from vultron.metadata.planning import pyright_changed
from vultron.metadata.planning.ci_mirror import DEFAULT_TIMEOUT
from vultron.metadata.planning.heavy_lock import under_heavy_lock
from vultron.metadata.planning.pyright_changed import (
    HEAVY_SLICE,
    HEAVY_SLICE_WAIT,
    PYRIGHT_ARGV,
    PyrightScope,
    PyrightScopeError,
    PyrightSlice,
    pyright_argv,
    select_files,
    select_slice,
)
from vultron.metadata.text_cache import CACHE_DIR_ENV

_REPO_ROOT = Path(__file__).parents[2]


@pytest.fixture(autouse=True)
def _empty_text_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Index test files afresh, never into the host's shared cache."""
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / "text-cache"))


#: The project's scope as `pyrightconfig.json` declares it, in its shapes: a
#: directory, a `**` glob, a nested directory and a top-level one.
_SCOPE = PyrightScope(
    include=("vultron", "test"),
    exclude=("**/__pycache__", "site", "docs", "vultron/core/models/csaf"),
)


def _touch(root: Path, *paths: str) -> None:
    for path in paths:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x = 1\n", encoding="utf-8")


@pytest.mark.spec("PAD-18-026")
def test_selects_changed_python_files_inside_the_scope(tmp_path: Path) -> None:
    inside = ["vultron/core/a.py", "test/core/test_a.py", "vultron/b.pyi"]
    outside = [
        "scripts/tool.py",  # ruff lints it; pyright's scope does not hold it
        ".agents/skills/x/run.py",
        "docs/hook.py",  # excluded by name
        "vultron/core/models/csaf/generated.py",  # excluded nested directory
        "vultron/core/__pycache__/a.py",  # excluded by a `**` glob
    ]
    not_python = ["vultron/core/AGENTS.md", "test/fixtures/x.json"]
    _touch(tmp_path, *inside, *outside, *not_python)

    selected = select_files([*outside, *not_python, *inside], _SCOPE, tmp_path)

    assert selected == sorted(inside)


@pytest.mark.spec("PAD-18-026")
def test_a_deleted_file_is_not_selected(tmp_path: Path) -> None:
    _touch(tmp_path, "vultron/kept.py")
    selected = select_files(
        ["vultron/kept.py", "vultron/deleted.py"], _SCOPE, tmp_path
    )
    assert selected == ["vultron/kept.py"]


@pytest.mark.spec("PAD-18-026")
def test_no_changed_python_file_selects_nothing(tmp_path: Path) -> None:
    _touch(tmp_path, "notes/x.md", "specs/y.yaml")
    assert select_files(["notes/x.md", "specs/y.yaml"], _SCOPE, tmp_path) == []


@pytest.mark.spec("PAD-18-026")
def test_a_path_listed_twice_is_checked_once(tmp_path: Path) -> None:
    # `changed_paths` lists a renamed path under both names; a duplicate
    # would only make pyright read the file twice.
    _touch(tmp_path, "vultron/a.py")
    assert select_files(["vultron/a.py"] * 2, _SCOPE, tmp_path) == [
        "vultron/a.py"
    ]


def test_scope_matches_a_file_a_directory_and_a_glob() -> None:
    scope = PyrightScope(include=("pkg/one.py", "src/", "lib/**/gen"))
    assert scope.covers("pkg/one.py")
    assert not scope.covers("pkg/two.py")
    assert scope.covers("src/deep/mod.py")  # a trailing slash is a directory
    assert scope.covers("lib/a/b/gen/mod.py")
    assert not scope.covers("srcx/mod.py")  # a prefix is not a parent


@pytest.mark.parametrize("root_pattern", ["", ".", "./"])
def test_an_include_of_the_root_covers_every_path(root_pattern: str) -> None:
    scope = PyrightScope(include=(root_pattern,), exclude=("docs",))
    assert scope.covers("vultron/a.py")
    assert scope.covers("top.py")
    assert not scope.covers("docs/hook.py")


def test_the_scope_is_read_from_pyrightconfig() -> None:
    """The selection reads the scope CI's run reads (IMPLTS-07-021)."""
    config = json.loads(
        (_REPO_ROOT / "pyrightconfig.json").read_text(encoding="utf-8")
    )
    scope = PyrightScope.load(_REPO_ROOT)
    assert scope.include == tuple(config["include"])
    assert scope.exclude == tuple(config.get("exclude", []))


@pytest.mark.parametrize(
    ("text", "fault"),
    [
        ("{not json", "Expecting property name"),
        ("{}", "no 'include' list"),
        ('{"include": []}', "no 'include' list"),
        ('{"include": ["src"], "exclude": [1]}', "'exclude' is not a list"),
        ('["src"]', "no 'include' list"),  # the top level is not an object
        ('{"include": ["src", 1]}', "no 'include' list"),  # a non-path entry
    ],
)
def test_a_config_without_a_usable_scope_is_refused(
    tmp_path: Path, text: str, fault: str
) -> None:
    (tmp_path / "pyrightconfig.json").write_text(text, encoding="utf-8")
    with pytest.raises(PyrightScopeError, match=fault):
        PyrightScope.load(tmp_path)


def test_a_missing_config_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PyrightScopeError, match=r"pyrightconfig\.json"):
        PyrightScope.load(tmp_path)


@pytest.mark.spec("PAD-18-026")
def test_a_slice_lists_a_changed_test_once_and_as_changed(
    tmp_path: Path,
) -> None:
    changed = ["vultron/a.py", "test/test_a.py"]
    importing = ["test/test_a.py", "test/test_b.py"]
    _touch(tmp_path, *changed, *importing)

    chosen = select_slice(changed, importing, _SCOPE, tmp_path)

    assert chosen == PyrightSlice(
        changed=("test/test_a.py", "vultron/a.py"),
        importing=("test/test_b.py",),
    )
    assert chosen.files == ["test/test_a.py", "test/test_b.py", "vultron/a.py"]


@pytest.mark.spec("PAD-18-026")
def test_an_importing_file_passes_the_same_scope_filter(
    tmp_path: Path,
) -> None:
    """An importer outside pyright's scope is one CI never checks either."""
    _touch(tmp_path, "vultron/a.py", "docs/test_hook.py")
    chosen = select_slice(
        ["vultron/a.py"],
        ["docs/test_hook.py", "test/test_gone.py"],  # excluded, and deleted
        _SCOPE,
        tmp_path,
    )
    assert chosen.importing == ()


# --- The command, on a real branch ------------------------------------------


@pytest.fixture
def branch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository whose ``origin/main`` is its base and HEAD a branch on it."""
    (tmp_path / "pyrightconfig.json").write_text(
        json.dumps({"include": ["src"], "exclude": ["src/gen"]}),
        encoding="utf-8",
    )
    _touch(tmp_path, "src/old.py", "src/stay.py")
    commit_base(tmp_path)
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tmp_path, "checkout", "-q", "-b", "work")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _record_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[Sequence[str], Path]]:
    calls: list[tuple[Sequence[str], Path]] = []

    def call(argv: Sequence[str], cwd: Path) -> int:
        calls.append((argv, cwd))
        return 1

    monkeypatch.setattr(pyright_changed.subprocess, "call", call)
    return calls


@pytest.mark.spec("PAD-18-026")
def test_the_command_checks_committed_uncommitted_and_untracked_files(
    branch: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _touch(branch, "src/committed.py")
    (branch / "src/old.py").unlink()
    commit_all(branch)
    (branch / "src/stay.py").write_text("x = 2\n", encoding="utf-8")
    _touch(branch, "src/untracked.py", "src/gen/skipped.py", "other/out.py")
    calls = _record_calls(monkeypatch)

    status = pyright_changed.main([])

    files = ["src/committed.py", "src/stay.py", "src/untracked.py"]
    assert calls == [([*PYRIGHT_ARGV, *files], branch)]
    assert status == 1, "pyright's exit status is the command's"
    assert "checking 3 file(s): 3 changed" in capsys.readouterr().out


@pytest.mark.spec("PAD-18-026")
def test_the_command_passes_without_pyright_when_nothing_is_in_scope(
    branch: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _touch(branch, "README.md", "other/out.py")
    calls = _record_calls(monkeypatch)

    assert pyright_changed.main([]) == 0
    assert calls == []
    assert "nothing to check" in capsys.readouterr().out


def test_a_non_ascii_path_is_selected_by_its_real_name(
    branch: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """git C-quotes such a path by default, which would name no file."""
    _touch(branch, "src/café.py")
    commit_all(branch)
    _touch(branch, "src/naïve.py")

    assert pyright_changed.main(["--list"]) == 0
    assert capsys.readouterr().out.split() == ["src/café.py", "src/naïve.py"]


def test_list_prints_the_selection_and_runs_nothing(
    branch: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _touch(branch, "src/new.py")
    calls = _record_calls(monkeypatch)

    assert pyright_changed.main(["--list"]) == 0
    assert calls == []
    assert capsys.readouterr().out.split() == ["src/new.py"]


def test_an_unknown_base_is_reported_not_passed(
    branch: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A base it cannot diff against must not read as "nothing changed"."""
    assert pyright_changed.main(["--base", "no-such-branch"]) == 2
    assert "pyright-changed:" in capsys.readouterr().err


# --- The test files importing a change (#7036) -------------------------------


@pytest.fixture
def package_branch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A branch of a repository laid out as this one is: ``vultron``, ``test``.

    ``test/test_mod.py`` imports ``vultron.mod``, ``test/test_other.py``
    imports nothing from it, and ``tools/test_tool.py`` lies outside the scope.
    """
    (tmp_path / "pyrightconfig.json").write_text(
        json.dumps({"include": ["vultron", "test"]}), encoding="utf-8"
    )
    files = {
        "vultron/__init__.py": "",
        "vultron/mod.py": "def f(x: int) -> int:\n    return x\n",
        "vultron/other.py": "def g() -> int:\n    return 1\n",
        "test/__init__.py": "",
        "test/test_mod.py": (
            "from vultron.mod import f\n\n\n"
            "def test_f() -> None:\n    assert f(1) == 1\n"
        ),
        "test/test_other.py": (
            "from vultron.other import g\n\n\n"
            "def test_g() -> None:\n    assert g() == 1\n"
        ),
    }
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    commit_base(tmp_path)
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tmp_path, "checkout", "-q", "-b", "work")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.spec("PAD-18-026")
def test_an_unchanged_test_importing_a_changed_module_is_checked(
    package_branch: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A changed signature breaks its caller in a test the diff never touched."""
    (package_branch / "vultron/mod.py").write_text(
        "def f(x: str) -> str:\n    return x\n", encoding="utf-8"
    )
    calls = _record_calls(monkeypatch)

    pyright_changed.main([])

    files = ["test/test_mod.py", "vultron/mod.py"]
    assert calls == [([*PYRIGHT_ARGV, *files], package_branch)]
    out = capsys.readouterr().out
    assert "checking 2 file(s): 1 changed, 1 test(s) targeted-tests" in out


@pytest.mark.spec("PAD-18-026")
def test_a_deleted_module_selects_its_importers(
    package_branch: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A test importing a module that no longer exists is a pyright error."""
    (package_branch / "vultron/mod.py").unlink()

    assert pyright_changed.main(["--list"]) == 0
    assert capsys.readouterr().out.split() == ["test/test_mod.py"]


@pytest.mark.spec("PAD-18-026")
def test_a_changed_test_helper_selects_the_tests_importing_it(
    package_branch: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    helper = package_branch / "test/helper.py"
    helper.write_text("VALUE = 1\n", encoding="utf-8")
    (package_branch / "test/test_other.py").write_text(
        "from test.helper import VALUE\n\n\n"
        "def test_value() -> None:\n    assert VALUE == 1\n",
        encoding="utf-8",
    )
    commit_all(package_branch)
    git(package_branch, "update-ref", "refs/remotes/origin/main", "HEAD")
    helper.write_text("VALUE = 2\n", encoding="utf-8")

    assert pyright_changed.main(["--list"]) == 0
    assert capsys.readouterr().out.split() == [
        "test/helper.py",
        "test/test_other.py",
    ]


@pytest.mark.spec("PAD-18-026")
def test_a_diff_with_no_package_python_builds_no_index(
    package_branch: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The index parses every test file; a docs change has no importer."""

    def refuse(*args: object) -> None:
        raise AssertionError("the import index was built")

    monkeypatch.setattr(pyright_changed, "branch_selection", refuse)
    (package_branch / "README.md").write_text("x\n", encoding="utf-8")

    assert pyright_changed.main(["--list"]) == 0
    assert capsys.readouterr().out.split() == []


@pytest.mark.spec("PAD-18-026")
def test_a_large_slice_runs_pyright_in_a_heavy_check_slot() -> None:
    """Hundreds of importers cost what a heavy check costs (#5947)."""
    small = [f"test/test_{i}.py" for i in range(HEAVY_SLICE)]
    large = [*small, "test/test_one_more.py"]

    assert pyright_argv(small) == [*PYRIGHT_ARGV, *small]
    assert pyright_argv(large) == list(
        under_heavy_lock((*PYRIGHT_ARGV, *large), wait=HEAVY_SLICE_WAIT)
    )


def test_the_slot_wait_ends_inside_the_mirror_check_timeout() -> None:
    """A wait past the mirror's timeout would read as a pyright timeout."""
    assert HEAVY_SLICE_WAIT < DEFAULT_TIMEOUT


@pytest.mark.parametrize(
    "fault",
    [
        OSError("test/test_mod.py: permission denied"),
        UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"),
    ],
)
def test_a_test_file_the_index_cannot_read_is_reported_not_raised(
    package_branch: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fault: Exception,
) -> None:
    """An unreadable or non-UTF-8 test file exits 2 with one line."""

    def unreadable(*args: object) -> None:
        raise fault

    monkeypatch.setattr(pyright_changed, "branch_selection", unreadable)
    (package_branch / "vultron/mod.py").write_text("y = 1\n", encoding="utf-8")
    calls = _record_calls(monkeypatch)

    assert pyright_changed.main([]) == 2
    assert calls == []
    assert capsys.readouterr().err.startswith("pyright-changed: ")
