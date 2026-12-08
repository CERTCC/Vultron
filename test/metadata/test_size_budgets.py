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
"""Tests for :mod:`vultron.metadata.size_budgets`.

The growth-guard cases build a throwaway repository, so they show each size
ratchet's PR-only guard failing a file that grew and passing one that
shrank, was renamed or was left alone.
"""

from pathlib import Path

import pytest

from test.metadata._git_repo import commit_all, commit_base, git
from vultron.metadata.size_budgets import (
    Growth,
    byte_size,
    grown,
    grown_since_base,
    line_count,
    measured,
)
from vultron.metadata.specs.growth_guard import BaseUnavailableError


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _lines(n: int) -> str:
    return "".join(f"x = {i}\n" for i in range(n))


class TestMeasures:
    def test_a_final_line_without_a_newline_counts(self) -> None:
        assert line_count("a\nb") == 2
        assert line_count("a\nb\n") == 2

    def test_bytes_count_utf8_not_characters(self) -> None:
        assert byte_size("é") == 2

    def test_a_missing_subject_has_no_size(self, tmp_path: Path) -> None:
        _write(tmp_path, "a.py", _lines(3))
        assert measured(tmp_path, ["a.py", "gone.py"], line_count) == {
            "a.py": 3
        }

    def test_a_non_utf8_subject_has_no_size(self, tmp_path: Path) -> None:
        _write(tmp_path, "a.py", _lines(3))
        (tmp_path / "binary.py").write_bytes(b"\xff\xfe\n")
        assert measured(tmp_path, ["a.py", "binary.py"], line_count) == {
            "a.py": 3
        }


class TestGrown:
    def test_only_a_larger_file_on_both_sides_grew(self) -> None:
        base = {"same": 5, "grew": 5, "shrank": 5, "removed": 5}
        head = {"same": 5, "grew": 6, "shrank": 4, "new": 900}
        assert grown(base, head) == {"grew": (5, 6)}


class TestGrownSinceBase:
    def _base_repo(self, root: Path) -> None:
        _write(root, "big.py", _lines(10))
        _write(root, "other.py", _lines(10))
        commit_base(root)
        git(root, "checkout", "-q", "-b", "work")

    def _check(self, root: Path, subjects: set[str] | None = None) -> Growth:
        return grown_since_base(
            {"big.py"} if subjects is None else subjects,
            line_count,
            repo_root=root,
            base_ref="base",
            require_base=True,
        )

    def test_a_grown_subject_fails(self, tmp_path: Path) -> None:
        self._base_repo(tmp_path)
        _write(tmp_path, "big.py", _lines(11))
        growth = self._check(tmp_path)
        assert growth.grown == {"big.py": (10, 11)}
        assert "big.py: 10 -> 11 lines" in growth.failure_message(
            "lines", "fix it"
        )

    def test_a_committed_growth_fails_too(self, tmp_path: Path) -> None:
        self._base_repo(tmp_path)
        _write(tmp_path, "big.py", _lines(12))
        commit_all(tmp_path)
        assert self._check(tmp_path).grown == {"big.py": (10, 12)}

    def test_a_shrunk_subject_passes(self, tmp_path: Path) -> None:
        self._base_repo(tmp_path)
        _write(tmp_path, "big.py", _lines(9))
        assert self._check(tmp_path).grown == {}

    def test_a_grown_file_outside_the_subjects_passes(
        self, tmp_path: Path
    ) -> None:
        self._base_repo(tmp_path)
        _write(tmp_path, "other.py", _lines(50))
        assert self._check(tmp_path).grown == {}

    def test_a_renamed_subject_is_not_a_growth(self, tmp_path: Path) -> None:
        # The absolute budget catches the new name; the growth guard has no
        # base size for it.
        self._base_repo(tmp_path)
        git(tmp_path, "mv", "big.py", "moved.py")
        _write(tmp_path, "moved.py", _lines(20))
        growth = self._check(tmp_path, {"big.py", "moved.py"})
        assert growth.grown == {}

    def test_no_subjects_compares_nothing(self, tmp_path: Path) -> None:
        self._base_repo(tmp_path)
        assert self._check(tmp_path, set()).grown == {}

    def test_a_missing_base_skips_when_not_required(
        self, tmp_path: Path
    ) -> None:
        self._base_repo(tmp_path)
        growth = grown_since_base(
            {"big.py"},
            line_count,
            repo_root=tmp_path,
            base_ref="no-such-ref",
            require_base=False,
        )
        assert growth.skipped
        assert growth.grown == {}

    def test_a_missing_base_raises_when_required(self, tmp_path: Path) -> None:
        self._base_repo(tmp_path)
        with pytest.raises(BaseUnavailableError):
            grown_since_base(
                {"big.py"},
                line_count,
                repo_root=tmp_path,
                base_ref="no-such-ref",
                require_base=True,
            )
