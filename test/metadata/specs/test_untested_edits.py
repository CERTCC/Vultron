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
"""Tests for :mod:`vultron.metadata.specs.untested_edits` (SR-05-019).

Each test builds a throwaway git repository whose ``base`` branch is the merge
base, then edits the working tree, which is the head side. At the base,
TST-01-001 is an untested protocol requirement, TST-01-002 a tested one and
TST-01-003 an untested project one.

Specs: SR-05-019, SR-05-020, SR-05-022.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml

from test.metadata._git_repo import commit_all, commit_base, git
from test.metadata.specs.conftest import spec_file_data
from vultron.metadata.specs import untested_edits
from vultron.metadata.specs.growth_guard import BASE_REF_ENV, CI_ENV
from vultron.metadata.specs.untested_edits import (
    UntestedEdits,
    edited_ids,
    untested_edits_since,
)

_STRICT_XFAIL = (
    '@pytest.mark.xfail(strict=True, reason="TST-01-001: not built.")'
)


def _row(
    spec_id: str,
    kind: str = "protocol",
    priority: str = "MUST",
    **extra: object,
) -> tuple[str, str, str, Mapping[str, object]]:
    return (spec_id, priority, kind, extra)


_BASE_ROWS = [
    _row("TST-01-001", verification="Inspection."),
    _row("TST-01-002", verification="Inspection."),
    _row("TST-01-003", "project", verification="Inspection."),
]


def _write_specs(root: Path, rows: list[tuple]) -> None:
    (root / "specs").mkdir(exist_ok=True)
    text = yaml.dump(spec_file_data(rows), width=1000)
    (root / "specs" / "specs.yaml").write_text(text, encoding="utf-8")


def _write_tests(root: Path, *spec_ids: str, decorator: str = "") -> None:
    (root / "test").mkdir(exist_ok=True)
    body = "".join(
        f'{decorator}\n@pytest.mark.spec("{sid}")\ndef test_{i}():\n'
        f"    pass\n\n"
        for i, sid in enumerate(spec_ids)
    )
    (root / "test" / "test_x.py").write_text(
        "import pytest\n\n" + body, encoding="utf-8"
    )


def _edit(root: Path, spec_id: str, **fields: object) -> None:
    """Rewrite the base corpus with *fields* set on *spec_id*."""
    _write_specs(
        root,
        [
            _edited(row, fields) if row[0] == spec_id else row
            for row in _BASE_ROWS
        ],
    )


def _edited(
    row: tuple[str, str, str, Mapping[str, object]],
    fields: Mapping[str, object],
) -> tuple[str, str, str, Mapping[str, object]]:
    spec_id, priority, kind, extra = row
    merged = {**extra, **fields}
    return (
        spec_id,
        str(merged.pop("priority", priority)),
        str(merged.pop("kind", kind)),
        merged,
    )


@pytest.fixture(autouse=True)
def _no_ci_base_ref(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run as a local checkout would, even when the suite runs in CI."""
    monkeypatch.delenv(BASE_REF_ENV, raising=False)
    monkeypatch.delenv(CI_ENV, raising=False)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _write_specs(tmp_path, _BASE_ROWS)
    _write_tests(tmp_path, "TST-01-002")
    commit_base(tmp_path)
    git(tmp_path, "checkout", "-q", "-b", "work")
    return tmp_path


def _edits(root: Path) -> UntestedEdits:
    return untested_edits_since(root, base_ref="base")


@pytest.mark.spec("SR-05-019")
class TestEditsThatFail:
    def test_a_changed_statement_is_reported(self, repo: Path) -> None:
        _edit(repo, "TST-01-001", statement="TST-01-001 states it anew")
        assert _edits(repo).ids == {"TST-01-001"}

    def test_a_changed_priority_is_reported(self, repo: Path) -> None:
        _edit(repo, "TST-01-001", priority="SHOULD")
        assert _edits(repo).ids == {"TST-01-001"}

    def test_a_changed_verification_is_reported(self, repo: Path) -> None:
        _edit(repo, "TST-01-001", verification="A unit test.")
        assert _edits(repo).ids == {"TST-01-001"}

    def test_an_added_verification_is_reported(self, tmp_path: Path) -> None:
        _write_specs(tmp_path, [_row("TST-01-001", priority="SHOULD")])
        commit_base(tmp_path)
        _write_specs(
            tmp_path,
            [_row("TST-01-001", priority="SHOULD", verification="A test.")],
        )
        assert _edits(tmp_path).ids == {"TST-01-001"}

    def test_a_changed_foundation_requirement_is_reported(
        self, tmp_path: Path
    ) -> None:
        _write_specs(
            tmp_path, [_row("TST-01-001", "foundation", tags=["as2"])]
        )
        commit_base(tmp_path)
        _write_specs(
            tmp_path,
            [
                _row(
                    "TST-01-001", "foundation", tags=["as2"], priority="SHOULD"
                )
            ],
        )
        assert _edits(tmp_path).ids == {"TST-01-001"}

    def test_a_relabel_between_the_kinds_with_an_edit_is_reported(
        self, repo: Path
    ) -> None:
        _edit(
            repo,
            "TST-01-001",
            kind="foundation",
            tags=["as2"],
            statement="TST-01-001 states it anew",
        )
        assert _edits(repo).ids == {"TST-01-001"}


@pytest.mark.spec("SR-05-019")
class TestChangesThatPass:
    def test_an_untouched_corpus_passes(self, repo: Path) -> None:
        edits = _edits(repo)
        assert edits.skipped is None
        assert edits.ids == frozenset()

    def test_a_rationale_edit_passes(self, repo: Path) -> None:
        _edit(repo, "TST-01-001", rationale="A better reason.")
        assert _edits(repo).ids == frozenset()

    def test_a_tag_edit_passes(self, repo: Path) -> None:
        _edit(repo, "TST-01-001", tags=["tooling"])
        assert _edits(repo).ids == frozenset()

    def test_a_whitespace_only_edit_passes(self, repo: Path) -> None:
        """A rewrap, a doubled space or a kept final newline is no edit."""
        _edit(
            repo,
            "TST-01-001",
            statement="TST-01-001  states\nthe thing\n",
            verification="Inspection.\n",
        )
        assert _edits(repo).ids == frozenset()

    def test_a_step_edit_passes(self, tmp_path: Path) -> None:
        """A behavioral requirement's steps are not one of the three fields."""
        step = {"order": 1, "actor": "a", "action": "acts"}
        _write_specs(tmp_path, [_row("TST-01-001", steps=[step])])
        commit_base(tmp_path)
        moved = {**step, "action": "acts anew"}
        _write_specs(tmp_path, [_row("TST-01-001", steps=[moved])])
        assert _edits(tmp_path).ids == frozenset()

    def test_a_move_to_another_spec_file_passes(self, repo: Path) -> None:
        _write_specs(repo, _BASE_ROWS[1:])
        moved = spec_file_data(
            [_BASE_ROWS[0]], file_id="TSU", group_id="TSU-01"
        )
        (repo / "specs" / "moved.yaml").write_text(
            yaml.dump(moved, width=1000), encoding="utf-8"
        )
        assert _edits(repo).ids == frozenset()

    def test_a_retirement_passes(self, repo: Path) -> None:
        _write_specs(repo, _BASE_ROWS[1:])
        assert _edits(repo).ids == frozenset()

    def test_a_relabel_out_of_both_kinds_passes(self, repo: Path) -> None:
        _edit(
            repo, "TST-01-001", kind="project", statement="Now project work."
        )
        assert _edits(repo).ids == frozenset()

    def test_an_edit_with_a_new_marker_passes(self, repo: Path) -> None:
        _edit(repo, "TST-01-001", statement="TST-01-001 states it anew")
        _write_tests(repo, "TST-01-001", "TST-01-002")
        assert _edits(repo).ids == frozenset()

    def test_an_edit_with_a_strict_xfail_marker_passes(
        self, repo: Path
    ) -> None:
        _edit(repo, "TST-01-001", statement="TST-01-001 states it anew")
        _write_tests(repo, "TST-01-001", decorator=_STRICT_XFAIL)
        (repo / "test" / "test_y.py").write_text(
            'import pytest\n\n@pytest.mark.spec("TST-01-002")\n'
            "def test_y():\n    pass\n",
            encoding="utf-8",
        )
        assert _edits(repo).ids == frozenset()

    def test_an_edit_to_a_tested_requirement_passes(self, repo: Path) -> None:
        _edit(repo, "TST-01-002", statement="TST-01-002 states it anew")
        assert _edits(repo).ids == frozenset()

    def test_an_edit_to_another_kind_passes(self, repo: Path) -> None:
        _edit(repo, "TST-01-003", statement="TST-01-003 states it anew")
        assert _edits(repo).ids == frozenset()

    def test_a_new_requirement_is_not_an_edit(self, repo: Path) -> None:
        """A new untested requirement is the SR-05-005 guard's to fail."""
        _write_specs(repo, [*_BASE_ROWS, _row("TST-01-004")])
        assert _edits(repo).ids == frozenset()

    def test_an_edit_that_drops_the_last_marker_is_not_an_edit(
        self, repo: Path
    ) -> None:
        """A requirement tested at the base is the SR-05-005 guard's."""
        _edit(repo, "TST-01-002", statement="TST-01-002 states it anew")
        _write_tests(repo)
        assert _edits(repo).ids == frozenset()


@pytest.mark.spec("SR-05-019")
def test_without_a_base_ref_the_check_skips(tmp_path: Path) -> None:
    _write_specs(tmp_path, _BASE_ROWS)
    commit_base(tmp_path)
    edits = untested_edits_since(tmp_path, base_ref="no-such-ref")
    assert edits.skipped is not None
    assert edits.ids == frozenset()


@pytest.mark.spec("SR-05-022")
def test_a_committed_edit_is_compared_from_merge_base(repo: Path) -> None:
    """A committed branch edit is caught: the base is the merge base."""
    _edit(repo, "TST-01-001", statement="TST-01-001 states it anew")
    commit_all(repo)
    assert _edits(repo).ids == {"TST-01-001"}


@pytest.mark.spec("SR-05-019")
def test_test_sources_stand_for_the_working_tree(repo: Path) -> None:
    """The caller's test texts are read instead of ``test/``."""
    _edit(repo, "TST-01-001", statement="TST-01-001 states it anew")
    marked = (
        'import pytest\n\n@pytest.mark.spec("TST-01-001")\n'
        "def test_it():\n    pass\n"
    )
    edits = untested_edits_since(repo, base_ref="base", test_sources=[marked])
    assert edits.ids == frozenset()


@pytest.mark.spec("SR-05-019")
def test_edited_ids_compares_records_present_on_both_sides() -> None:
    base = {"A": "a", "B": "b", "C": "c"}
    head = {"A": "a2", "B": "b", "D": "d"}
    assert edited_ids(base, head) == {"A"}


@pytest.mark.spec("SR-05-019")
class TestBaseReads:
    """The base's ``test/`` is read only when an edit could be reported."""

    @pytest.fixture
    def reads(self, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
        seen: list[Path] = []
        real = untested_edits.base_marked_ids

        def spy(root: Path) -> frozenset[str]:
            seen.append(root)
            return real(root)

        monkeypatch.setattr(untested_edits, "base_marked_ids", spy)
        return seen

    def test_a_test_only_change_reads_no_base_tests(
        self, repo: Path, reads: list[Path]
    ) -> None:
        _write_tests(repo, "TST-01-001", "TST-01-002")
        assert _edits(repo).ids == frozenset()
        assert reads == []

    def test_an_edit_to_a_tested_requirement_reads_no_base_tests(
        self, repo: Path, reads: list[Path]
    ) -> None:
        _edit(repo, "TST-01-002", statement="TST-01-002 states it anew")
        assert _edits(repo).ids == frozenset()
        assert reads == []

    def test_an_untested_edit_reads_the_changed_base_tests(
        self, repo: Path, reads: list[Path]
    ) -> None:
        _edit(repo, "TST-01-001", statement="TST-01-001 states it anew")
        _write_tests(repo, "TST-01-002", "TST-01-003")
        assert _edits(repo).ids == {"TST-01-001"}
        assert len(reads) == 1

    def test_an_untested_edit_with_tests_unchanged_reads_no_copy(
        self, repo: Path, reads: list[Path]
    ) -> None:
        """Unchanged ``test/`` is the base's, so the head stands for it."""
        _edit(repo, "TST-01-001", statement="TST-01-001 states it anew")
        assert _edits(repo).ids == {"TST-01-001"}
        assert reads == []

    def test_no_edit_reads_no_head_tests(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With no obligation edited, the head's ``test/`` is not read."""
        calls: list[object] = []

        def spy(*args: object, **kwargs: object) -> frozenset[str]:
            calls.append(args)
            return frozenset()

        monkeypatch.setattr(untested_edits, "marked_ids", spy)
        _edit(repo, "TST-01-001", rationale="Explained anew.")
        assert _edits(repo).ids == frozenset()
        assert calls == []

    def test_both_phases_read_one_base_commit(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The ``test/`` phase reads the commit the ``specs/`` phase read."""
        refs: list[object] = []
        real = untested_edits.compare_with_base

        def spy(*args: object, **kwargs: object) -> object:
            refs.append(kwargs["base_ref"])
            return real(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(untested_edits, "compare_with_base", spy)
        _edit(repo, "TST-01-001", statement="TST-01-001 states it anew")
        _write_tests(repo, "TST-01-002", "TST-01-003")
        edits = _edits(repo)
        assert refs == ["base", edits.base]


@pytest.mark.spec("SR-05-020")
class TestFailureMessage:
    def test_the_message_lists_each_edited_id(self) -> None:
        edits = UntestedEdits(
            "0123456789abcdef", frozenset({"TST-01-002", "TST-01-001"})
        )
        message = edits.failure_message()
        assert "2 untested protocol or foundation requirement(s)" in message
        assert "merge base 0123456789ab" in message
        assert "  TST-01-001\n  TST-01-002\n" in message
        assert "strict xfail" in message
