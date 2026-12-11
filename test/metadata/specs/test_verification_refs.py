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
"""Tests for :mod:`vultron.metadata.specs.verification_refs`.

Requirements: MS-10-010, MS-10-011 and MS-10-043.

Synthetic spec IDs (``TST-``) are allowed here: SR-04-008 exempts
``test/metadata/specs/``.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from test.metadata.specs._helpers import write_yaml
from test.metadata.specs.conftest import (
    lint_clean_spec_file_data,
    spec_file_data,
)
from vultron.metadata.specs.lint import lint
from vultron.metadata.specs.registry import load_registry
from vultron.metadata.specs.schema import BehavioralSpec, StatementSpec
from vultron.metadata.specs.verification_refs import (
    SuiteIndex,
    changed_requirement_ids,
    check_directory_only_clauses,
    check_test_refs,
    clause_refs,
    directory_only_problem,
    index_module,
    named_tests_lack_marker,
    requirement_fingerprints,
    unmarked_named_test_ids,
    unresolved_test_refs,
)

_MODULE_A = """
import pytest


def test_alpha():
    pass


@pytest.mark.spec("TST-01-001")
class TestGroup:
    def test_beta(self):
        pass

    class TestInner:
        def test_gamma(self):
            pass

    def helper(self):
        def test_nested_in_a_function():
            pass
"""

_MODULE_B = """
def test_only_in_b():
    pass
"""


def _tree(root: Path) -> SuiteIndex:
    files = {
        "test/pkg/test_a.py": _MODULE_A,
        "test/other/test_b.py": _MODULE_B,
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return SuiteIndex.build(root)


def _write_specs(root: Path, data: dict) -> Path:
    """Write *data* as the one spec file under ``root/specs``; return the dir."""
    specs = root / "specs"
    specs.mkdir(exist_ok=True)
    write_yaml(specs, data)
    return specs


def _spec(
    root: Path, verification: str, kind: str = "project"
) -> BehavioralSpec | StatementSpec:
    specs = _write_specs(
        root,
        spec_file_data(
            [("TST-01-001", "MUST", kind, {"verification": verification})]
        ),
    )
    return load_registry(specs).all_specs["TST-01-001"]


class TestIndexModule:
    def test_nodes_follow_the_class_chain(self) -> None:
        module = index_module(Path("test_a.py"), _MODULE_A)
        assert {
            "test_alpha",
            "TestGroup",
            "TestGroup::test_beta",
            "TestGroup::TestInner",
            "TestGroup::TestInner::test_gamma",
            "TestGroup::helper",
        } <= module.nodes

    def test_a_def_inside_a_function_is_a_name_not_a_node(self) -> None:
        module = index_module(Path("test_a.py"), _MODULE_A)
        assert "test_nested_in_a_function" in module.names
        assert not any(
            n.endswith("test_nested_in_a_function") for n in module.nodes
        )

    def test_the_module_stem_is_a_name(self) -> None:
        assert "test_a" in index_module(Path("test_a.py"), _MODULE_A).names


class TestClauseRefs:
    def test_reads_files_nodes_dirs_and_names(self, tmp_path: Path) -> None:
        index = _tree(tmp_path)
        refs = clause_refs(
            "`test/pkg/test_a.py::TestGroup::test_beta` and `test_only_in_b` "
            "in `test/other/`; `test_a.py` too, and `test_prefix_*`.",
            index,
        )
        assert refs.files == ("test/pkg/test_a.py",)
        assert refs.nodes == (("test/pkg/test_a.py", "TestGroup::test_beta"),)
        assert refs.dirs == ("test/other/",)
        assert refs.names == ("test_only_in_b", "test_prefix_*")

    def test_a_file_path_is_not_a_directory_reference(
        self, tmp_path: Path
    ) -> None:
        refs = clause_refs("`test/pkg/test_a.py`", _tree(tmp_path))
        assert refs.dirs == ()


@pytest.mark.spec("MS-10-010")
class TestUnresolvedTestRefs:
    def _problems(self, tmp_path: Path, verification: str) -> list[str]:
        index = _tree(tmp_path)
        spec = _spec(tmp_path, verification)
        return unresolved_test_refs("TST-01-001", spec, index)

    def test_a_resolved_name_passes(self, tmp_path: Path) -> None:
        assert self._problems(tmp_path, "`test_alpha` checks it.") == []

    def test_an_unresolved_name_is_reported(self, tmp_path: Path) -> None:
        (problem,) = self._problems(tmp_path, "`test_missing` checks it.")
        assert "`test_missing`" in problem
        assert "no test file defines it" in problem

    def test_a_name_in_a_module_other_than_the_one_named_is_reported(
        self, tmp_path: Path
    ) -> None:
        (problem,) = self._problems(
            tmp_path, "`test_only_in_b` in `test/pkg/test_a.py` checks it."
        )
        assert "defined in test/other/test_b.py" in problem

    def test_a_name_under_a_named_directory_passes(
        self, tmp_path: Path
    ) -> None:
        verification = "`test_only_in_b` in `test/other/` checks it."
        assert self._problems(tmp_path, verification) == []

    def test_a_name_resolves_against_any_named_file(
        self, tmp_path: Path
    ) -> None:
        verification = (
            "`test_alpha` and `test_only_in_b` in `test/pkg/test_a.py` and "
            "`test/other/test_b.py`."
        )
        assert self._problems(tmp_path, verification) == []

    def test_a_full_node_path_passes(self, tmp_path: Path) -> None:
        verification = "`test/pkg/test_a.py::TestGroup::TestInner::test_gamma`"
        assert self._problems(tmp_path, verification) == []

    def test_a_method_named_without_its_class_is_reported(
        self, tmp_path: Path
    ) -> None:
        (problem,) = self._problems(
            tmp_path, "`test/pkg/test_a.py::test_beta` checks it."
        )
        assert "`test_beta` is not a test in test/pkg/test_a.py" in problem

    def test_a_parametrized_node_resolves_without_its_id(
        self, tmp_path: Path
    ) -> None:
        verification = "`test/pkg/test_a.py::test_alpha[case-1]`"
        assert self._problems(tmp_path, verification) == []

    def test_a_node_in_a_missing_file_is_left_to_ms_15_001(
        self, tmp_path: Path
    ) -> None:
        assert self._problems(tmp_path, "`test/pkg/test_gone.py::x`") == []

    def test_a_prefix_pattern_resolves_on_any_match(
        self, tmp_path: Path
    ) -> None:
        assert self._problems(tmp_path, "the `test_alp*` tests") == []
        (problem,) = self._problems(tmp_path, "the `test_zzz*` tests")
        assert "`test_zzz*`" in problem

    def test_a_test_file_name_is_not_a_test_name(self, tmp_path: Path) -> None:
        assert self._problems(tmp_path, "see test_a.py") == []

    def test_the_corpus_check_reports_through_lint(
        self, tmp_path: Path
    ) -> None:
        _tree(tmp_path)
        _spec(tmp_path, "`test_missing` checks it.")
        assert check_test_refs(
            load_registry(tmp_path / "specs"), tmp_path
        ) == [
            "TST-01-001: verification names `test_missing`, but no test file "
            "defines it. Point at the test that exists, or write the missing "
            "test (MS-10-010)."
        ]
        assert lint(tmp_path / "specs", adr_dir=tmp_path / "no-adrs") == 1
        _spec(tmp_path, "`test_alpha` checks it.")
        assert lint(tmp_path / "specs", adr_dir=tmp_path / "no-adrs") == 0


@pytest.mark.spec("MS-10-011")
class TestNamedTestsLackMarker:
    def test_a_marked_named_file_passes(self, tmp_path: Path) -> None:
        index = _tree(tmp_path)
        spec = _spec(tmp_path, "`test/pkg/test_a.py` checks it.", "protocol")
        assert not named_tests_lack_marker("TST-01-001", spec, index)

    def test_an_unmarked_named_file_fails(self, tmp_path: Path) -> None:
        index = _tree(tmp_path)
        spec = _spec(tmp_path, "`test/other/test_b.py` checks it.", "protocol")
        assert named_tests_lack_marker("TST-01-001", spec, index)

    def test_a_marker_only_in_a_string_does_not_mark_the_file(
        self, tmp_path: Path
    ) -> None:
        """Marker text in a string literal is not a marker (#6062)."""
        _tree(tmp_path)
        (tmp_path / "test" / "other" / "test_b.py").write_text(
            "FIXTURE = '@pytest.mark.spec(\"TST-01-001\")'\n"
            "def test_only_in_b():\n    pass\n",
            encoding="utf-8",
        )
        index = SuiteIndex.build(tmp_path)
        spec = _spec(tmp_path, "`test/other/test_b.py` checks it.", "protocol")
        assert named_tests_lack_marker("TST-01-001", spec, index)

    def test_a_named_file_that_does_not_parse_is_named(
        self, tmp_path: Path
    ) -> None:
        """A marked file that does not parse raises with its path (#6062)."""
        _tree(tmp_path)
        broken = tmp_path / "test" / "other" / "test_b.py"
        broken.write_text(
            "@pytest.mark.spec('TST-01-001')\ndef (:\n", encoding="utf-8"
        )
        index = SuiteIndex.build(tmp_path)
        spec = _spec(tmp_path, "`test/other/test_b.py` checks it.", "protocol")
        with pytest.raises(SyntaxError) as raised:
            named_tests_lack_marker("TST-01-001", spec, index)
        assert raised.value.filename is not None
        assert raised.value.filename.endswith("test/other/test_b.py")

    def test_one_marked_file_among_several_is_enough(
        self, tmp_path: Path
    ) -> None:
        index = _tree(tmp_path)
        verification = "`test/other/test_b.py` and `test/pkg/test_a.py`"
        spec = _spec(tmp_path, verification, "foundation")
        assert not named_tests_lack_marker("TST-01-001", spec, index)

    def test_a_clause_naming_no_test_file_is_not_held(
        self, tmp_path: Path
    ) -> None:
        index = _tree(tmp_path)
        spec = _spec(tmp_path, "Inspection confirms it.", "protocol")
        assert not named_tests_lack_marker("TST-01-001", spec, index)

    def test_other_kinds_are_not_held(self, tmp_path: Path) -> None:
        index = _tree(tmp_path)
        spec = _spec(tmp_path, "`test/other/test_b.py` checks it.", "project")
        assert not named_tests_lack_marker("TST-01-001", spec, index)

    def test_the_extractor_lists_the_failing_ids(self, tmp_path: Path) -> None:
        _tree(tmp_path)
        _spec(tmp_path, "`test/other/test_b.py` checks it.", "protocol")
        assert unmarked_named_test_ids(tmp_path) == {"TST-01-001"}


def _lint_one_must(
    root: Path, extra: Mapping[str, object], kind: str = "protocol"
) -> int:
    """Lint one ``kind`` MUST that only its ``verification:`` can fail."""
    if kind == "foundation":
        # A foundation row names the standard it inherits from (MS-12-018).
        extra = {"tags": ["testing", "as2"], **extra}
    specs = _write_specs(
        root,
        lint_clean_spec_file_data([("TST-01-001", "MUST", kind, extra)]),
    )
    return lint(specs, adr_dir=root / "no-adrs")


@pytest.mark.spec("MS-10-043")
class TestDirectoryOnlyClauses:
    """An implementer-kind clause names a test file, not only a directory."""

    @pytest.mark.parametrize(
        "verification",
        [
            "Integration tests in `test/demo/` confirm it.",
            "Integration tests in `test/demo` confirm it.",
            "Tests under `test/pkg/` and `test/other/` check it.",
            "`test_alpha` in `test/pkg/` checks it.",
            "Inspection of `vultron/x.py` and tests in `test/pkg/` confirm it.",
            "Tests in `test/pkg/` with `test/pkg/conftest.py` fixtures.",
            "Tests in `test/pkg/` using `test/pkg/_helpers.py`.",
            "Tests in `test/pkg/` and `vultron/thing_test.py` check it.",
            "Tests in `test/pkg/` and `scripts/test_x.py` check it.",
            "Integration tests in test/demo.",
        ],
    )
    @pytest.mark.parametrize("kind", ["protocol", "foundation"])
    def test_an_implementer_clause_naming_only_a_directory_fails(
        self, tmp_path: Path, verification: str, kind: str
    ) -> None:
        _tree(tmp_path)
        spec = _spec(tmp_path, verification, kind)
        problem = directory_only_problem("TST-01-001", spec)
        assert problem is not None
        assert problem.startswith(f"TST-01-001: kind={kind}")
        assert "MS-10-043" in problem

    def test_the_error_names_every_directory(self, tmp_path: Path) -> None:
        spec = _spec(
            tmp_path, "Tests in `test/pkg/` and test/other.", "protocol"
        )
        problem = directory_only_problem("TST-01-001", spec)
        assert problem is not None
        assert "only `test/pkg/`, `test/other` (MS-10-043)" in problem

    @pytest.mark.parametrize(
        "verification",
        [
            "`test/pkg/test_a.py` checks it.",
            "Tests in `test/pkg/`, chiefly `test/pkg/test_a.py`, check it.",
            "`test/pkg/test_a.py::TestGroup::test_beta` checks it.",
            "Tests in `test/pkg/`, chiefly `test/pkg/test_planned.py`.",
            "Tests in `test/pkg/`, chiefly `test/pkg/thing_test.py`.",
            "Inspection of `vultron/x.py` confirms it.",
            "`integration_tests/demo/run_demo_integration_test.sh` runs it.",
            "Its input is the fixture `test/fixtures/case.json`.",
            "The modules matching `test/pkg/test_*.py` check it.",
            "It is checked by `test/pkg/test_a.py`.",
            "`test_alpha` checks it.",
            "A unit test checks it.",
        ],
    )
    def test_a_clause_naming_a_test_module_or_no_directory_passes(
        self, tmp_path: Path, verification: str
    ) -> None:
        """A named test module passes whether or not it exists yet: a
        missing one is MS-15-001's finding, not this check's."""
        _tree(tmp_path)
        spec = _spec(tmp_path, verification, "protocol")
        assert directory_only_problem("TST-01-001", spec) is None

    def test_a_clause_with_no_verification_is_not_held(
        self, tmp_path: Path
    ) -> None:
        specs = tmp_path / "specs"
        specs.mkdir()
        write_yaml(
            specs,
            spec_file_data(
                [("TST-01-001", "SHOULD", "protocol", {"testable": False})]
            ),
        )
        spec = load_registry(specs).all_specs["TST-01-001"]
        assert directory_only_problem("TST-01-001", spec) is None

    @pytest.mark.parametrize("kind", ["architecture", "process", "project"])
    def test_other_kinds_are_not_held(self, tmp_path: Path, kind: str) -> None:
        spec = _spec(tmp_path, "Tests in `test/demo/` confirm it.", kind)
        assert directory_only_problem("TST-01-001", spec) is None

    @pytest.mark.parametrize("kind", ["protocol", "foundation"])
    def test_the_corpus_check_fails_lint(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str
    ) -> None:
        _tree(tmp_path)
        verification = {"verification": "Tests in `test/pkg/` confirm it."}
        assert _lint_one_must(tmp_path, verification, kind) == 1
        registry = load_registry(tmp_path / "specs")
        assert check_directory_only_clauses(registry) == [
            f"TST-01-001: kind={kind} verification names no test file, only "
            "`test/pkg/` (MS-10-043). Name the test file that carries "
            '@pytest.mark.spec("TST-01-001") and say what it asserts.'
        ]
        assert "MS-10-043" in capsys.readouterr().err
        named = {"verification": "`test/pkg/test_a.py` checks it."}
        assert _lint_one_must(tmp_path, named, kind) == 0
        assert "[ERROR]" not in capsys.readouterr().err

    def test_a_spec_written_before_its_test_passes_lint(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A named test module that does not exist yet, with MS-15-001's
        ``phantom_path_ref`` suppressed, is not read as directory-only."""
        _tree(tmp_path)
        extra = {
            "verification": "Tests in `test/pkg/`, in `test/pkg/test_future.py`.",
            "lint_suppress": ["phantom_path_ref"],
        }
        assert _lint_one_must(tmp_path, extra) == 0
        assert "MS-10-043" not in capsys.readouterr().err


class TestChangedRequirementIds:
    def test_new_and_changed_ids_are_listed(self) -> None:
        base = {"A": "1", "B": "2", "C": "3"}
        head = {"A": "1", "B": "changed", "D": "new"}
        assert changed_requirement_ids(base, head) == {"B", "D"}

    def test_fingerprints_change_with_any_field(self, tmp_path: Path) -> None:
        _spec(tmp_path, "`test_alpha` checks it.")
        before = requirement_fingerprints(tmp_path)
        _spec(tmp_path, "`test_alpha` checks it, again.")
        after = requirement_fingerprints(tmp_path)
        assert changed_requirement_ids(before, after) == {"TST-01-001"}
