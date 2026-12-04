"""Tests for vultron.metadata.specs.coverage (SR-05-004, SR-05-005, SR-05-017,
SR-05-018)."""

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from _pytest.monkeypatch import MonkeyPatch

from vultron.metadata.specs.coverage import (
    CoverageState,
    ImplementerCoverageReport,
    RequirementCoverage,
    collect_marked_ids,
    compute_implementer_coverage,
    main,
    uncovered_implementer_ids,
)
from vultron.metadata.specs.registry import SpecRegistry, load_registry
from vultron.metadata.specs.schema import SpecKind

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_PROTOCOL_YAML = {
    "id": "CVG",
    "title": "Coverage Test Specs",
    "description": "Minimal spec file for coverage reporter tests",
    "scope": ["production"],
    "groups": [
        {
            "id": "CVG-01",
            "title": "Protocol Group",
            "specs": [
                {
                    "id": "CVG-01-001",
                    "priority": "MUST",
                    "kind": "protocol",
                    "statement": "CVG-01-001 MUST be covered",
                    "rationale": "Because testing.",
                },
                {
                    "id": "CVG-01-002",
                    "priority": "MUST",
                    "kind": "protocol",
                    "statement": "CVG-01-002 MUST also be covered",
                    "rationale": "Because testing.",
                },
                {
                    "id": "CVG-01-003",
                    "priority": "SHOULD",
                    "kind": "project",
                    "statement": "CVG-01-003 is project-kind (not counted)",
                    "rationale": "Because testing.",
                },
            ],
        }
    ],
}


@pytest.fixture
def spec_dir_with_protocol(tmp_path: Path) -> Path:
    """Spec directory containing two protocol-kind and one project-kind spec."""
    (tmp_path / "cvg_specs.yaml").write_text(yaml.dump(_PROTOCOL_YAML))
    return tmp_path


@pytest.fixture
def test_dir_with_markers(tmp_path: Path) -> Path:
    """Test directory with one marker for CVG-01-001 (one covered, one not)."""
    test_file = tmp_path / "test_sample.py"
    test_file.write_text(
        "import pytest\n"
        "\n"
        "@pytest.mark.spec('CVG-01-001')\n"
        "def test_something():\n"
        "    pass\n"
    )
    return tmp_path


@pytest.fixture
def test_dir_no_markers(tmp_path: Path) -> Path:
    """Test directory with no @pytest.mark.spec markers."""
    (tmp_path / "test_plain.py").write_text("def test_plain(): pass\n")
    return tmp_path


@pytest.fixture
def test_dir_full_coverage(tmp_path: Path) -> Path:
    """Test directory with markers for both protocol-kind specs."""
    test_file = tmp_path / "test_full.py"
    test_file.write_text(
        "import pytest\n"
        "\n"
        "@pytest.mark.spec('CVG-01-001')\n"
        "def test_one(): pass\n"
        "\n"
        "@pytest.mark.spec('CVG-01-002')\n"
        "def test_two(): pass\n"
    )
    return tmp_path


# ---------------------------------------------------------------------------
# ImplementerCoverageReport
# ---------------------------------------------------------------------------


def _report(*states: CoverageState) -> ImplementerCoverageReport:
    return ImplementerCoverageReport(
        requirements=tuple(
            RequirementCoverage(
                id=f"CVG-01-{n:03d}",
                kind=SpecKind.PROTOCOL,
                statement="A statement.",
                state=state,
            )
            for n, state in enumerate(states, start=1)
        )
    )


_V, _P, _X, _U = (
    CoverageState.VERIFIED,
    CoverageState.PARTLY_MET,
    CoverageState.XFAIL_ONLY,
    CoverageState.UNTESTED,
)


def test_coverage_pct_zero_when_none_verified() -> None:
    assert _report(_U, _U).verified_pct == 0.0


def test_coverage_pct_100_when_all_verified() -> None:
    assert _report(_V, _V, _V, _V).verified_pct == 100.0


def test_coverage_pct_50_when_half_verified() -> None:
    assert _report(_V, _V, _U, _U).verified_pct == 50.0


def test_coverage_pct_zero_total() -> None:
    """Zero total produces 0.0 to avoid division by zero."""
    assert _report().verified_pct == 0.0


@pytest.mark.spec("SR-05-017")
def test_coverage_pct_leaves_out_xfail_only_and_partly_met() -> None:
    """A held requirement counts in the total, never in the figure."""
    report = _report(_V, _P, _X, _X, _U)
    assert report.verified_pct == 20.0
    assert report.partly_met == ["CVG-01-002"]
    assert report.summary.model_dump() == {
        "total": 5,
        "verified": 1,
        "partly_met": 1,
        "xfail_only": 2,
        "untested": 1,
        "verified_pct": 20.0,
    }


# ---------------------------------------------------------------------------
# collect_marked_ids
# ---------------------------------------------------------------------------


def test_collect_marked_ids_finds_single_marker(
    test_dir_with_markers: Path,
) -> None:
    ids = collect_marked_ids(test_dir_with_markers)
    assert "CVG-01-001" in ids


def test_collect_marked_ids_empty_when_no_markers(
    test_dir_no_markers: Path,
) -> None:
    ids = collect_marked_ids(test_dir_no_markers)
    assert ids == frozenset()


def test_collect_marked_ids_skips_pycache(tmp_path: Path) -> None:
    """Files under __pycache__ are ignored."""
    cache_dir = tmp_path / "__pycache__"
    cache_dir.mkdir()
    (cache_dir / "test_cached.py").write_text(
        "@pytest.mark.spec('SHOULD-NOT-APPEAR')\ndef f(): pass\n"
    )
    ids = collect_marked_ids(tmp_path)
    assert "SHOULD-NOT-APPEAR" not in ids


def test_collect_marked_ids_returns_frozenset(
    test_dir_with_markers: Path,
) -> None:
    result = collect_marked_ids(test_dir_with_markers)
    assert isinstance(result, frozenset)


def test_collect_marked_ids_multiple_markers(
    test_dir_full_coverage: Path,
) -> None:
    ids = collect_marked_ids(test_dir_full_coverage)
    assert {"CVG-01-001", "CVG-01-002"} <= ids


def test_collect_marked_ids_reads_every_id_of_a_multi_id_marker(
    tmp_path: Path,
) -> None:
    """A marker naming several IDs covers each of them, not only the first."""
    (tmp_path / "test_multi.py").write_text(
        "@pytest.mark.spec(\"CVG-01-001\", 'CVG-01-002')\n"
        "@pytest.mark.spec(\n"
        '    "CVG-01-003",\n'
        '    "CVG-01-004",\n'
        ")\n"
        "def test_multi(): pass\n"
    )
    ids = collect_marked_ids(tmp_path)
    assert {"CVG-01-001", "CVG-01-002", "CVG-01-003", "CVG-01-004"} <= ids


def test_collect_marked_ids_reads_pytestmark_assignments(
    tmp_path: Path,
) -> None:
    """Module- and class-level ``pytestmark`` markers count like decorators."""
    (tmp_path / "test_pytestmark.py").write_text(
        'pytestmark = [pytest.mark.spec("CVG-01-001"), '
        'pytest.mark.spec("CVG-01-002")]\n'
        "class TestX:\n"
        '    pytestmark = pytest.mark.spec("CVG-01-003")\n'
    )
    ids = collect_marked_ids(tmp_path)
    assert {"CVG-01-001", "CVG-01-002", "CVG-01-003"} <= ids


def test_collect_marked_ids_ignores_keyword_argument_values(
    tmp_path: Path,
) -> None:
    """A keyword argument's string value is not a spec ID."""
    (tmp_path / "test_kwarg.py").write_text(
        '@pytest.mark.spec("CVG-01-001", reason="not-an-id")\n'
        "def test_k(): pass\n"
    )
    ids = collect_marked_ids(tmp_path)
    assert "CVG-01-001" in ids
    assert "not-an-id" not in ids


@pytest.mark.spec("SR-05-017")
@pytest.mark.parametrize(
    "source",
    [
        pytest.param(
            "FIXTURE = '@pytest.mark.spec(\"CVG-01-001\")'\n", id="string"
        ),
        pytest.param(
            "def test_writes_a_fixture(tmp_path):\n"
            '    (tmp_path / "test_x.py").write_text("""\n'
            "import pytest\n"
            '@pytest.mark.spec("CVG-01-001")\n'
            "def test_x(): pass\n"
            '""")\n',
            id="triple-quoted-fixture-body",
        ),
        pytest.param(
            '"""Docstring citing @pytest.mark.spec("CVG-01-001")."""\n',
            id="docstring",
        ),
        pytest.param('# @pytest.mark.spec("CVG-01-001")\n', id="comment"),
        pytest.param(
            "import pytest\n"
            "@pytest.bookmark.spec('CVG-01-001')\n"
            "def test_b(): pass\n",
            id="not-a-mark-attribute",
        ),
    ],
)
def test_collect_marked_ids_ignores_a_marker_inside_a_string_literal(
    tmp_path: Path, source: str
) -> None:
    """Marker text in a string or a comment is not a marker (#6062)."""
    (tmp_path / "test_fixture_writer.py").write_text(source)
    assert collect_marked_ids(tmp_path) == frozenset()


@pytest.mark.spec("SR-05-017")
def test_collect_marked_ids_reads_pytest_param_marks(tmp_path: Path) -> None:
    """A ``pytest.param(marks=...)`` spec marker counts like a decorator."""
    (tmp_path / "test_param.py").write_text(
        "import pytest\n"
        "@pytest.mark.parametrize('x', [\n"
        "    pytest.param(1, marks=pytest.mark.spec('CVG-01-001')),\n"
        "    pytest.param(2, marks=[pytest.mark.spec('CVG-01-002')]),\n"
        "])\n"
        "def test_p(x): pass\n"
    )
    assert collect_marked_ids(tmp_path) == {"CVG-01-001", "CVG-01-002"}


@pytest.mark.spec("SR-05-017")
def test_collect_marked_ids_reads_a_marker_built_in_a_factory(
    tmp_path: Path,
) -> None:
    """A marker the case reader cannot place in a test still counts."""
    (tmp_path / "test_factory.py").write_text(
        "import pytest\n"
        "def make():\n"
        "    @pytest.mark.spec('CVG-01-001')\n"
        "    def test_inner(): pass\n"
        "    return test_inner\n"
    )
    assert collect_marked_ids(tmp_path) == {"CVG-01-001"}


@pytest.mark.spec("SR-05-017")
def test_collect_marked_ids_reads_markers_far_from_their_definition(
    tmp_path: Path,
) -> None:
    """The reader walks only lines with marker text, and still finds every one.

    A decorator sits above its ``def`` line, a class decorator above a long
    class body, and a call's ID can sit on a later line than its ``mark``.
    """
    (tmp_path / "test_far.py").write_text(
        "import pytest\n"
        "@pytest.mark.spec('CVG-01-001')\n"
        "@pytest.mark.parametrize('x', [1])\n"
        "def test_a(x):\n"
        "    pass\n"
        "@pytest.mark.spec('CVG-01-002')\n"
        "class TestB:\n" + "    x = 1\n" * 20 + "    @pytest.mark.spec(\n"
        "        'CVG-01-003',\n"
        "    )\n"
        "    def test_c(self): pass\n"
    )
    assert collect_marked_ids(tmp_path) == {
        "CVG-01-001",
        "CVG-01-002",
        "CVG-01-003",
    }


@pytest.mark.spec("SR-05-017")
def test_collect_marked_ids_reads_a_bare_mark_import(tmp_path: Path) -> None:
    """``from pytest import mark`` then ``@mark.spec(...)`` is a marker."""
    (tmp_path / "test_bare.py").write_text(
        "from pytest import mark\n"
        "@mark.spec('CVG-01-001')\n"
        "def test_b(): pass\n"
    )
    assert collect_marked_ids(tmp_path) == {"CVG-01-001"}


def test_collect_marked_ids_names_a_file_that_does_not_parse(
    tmp_path: Path,
) -> None:
    """A marked file that does not parse raises, naming the file."""
    broken = tmp_path / "test_broken.py"
    broken.write_text("@pytest.mark.spec('CVG-01-001')\ndef (:\n")
    with pytest.raises(SyntaxError) as raised:
        collect_marked_ids(tmp_path)
    assert raised.value.filename == broken.as_posix()


# ---------------------------------------------------------------------------
# compute_implementer_coverage
# ---------------------------------------------------------------------------


@pytest.mark.spec("SR-05-004")
def test_compute_returns_report(
    spec_dir_with_protocol: Path, test_dir_with_markers: Path
) -> None:
    registry = load_registry(spec_dir_with_protocol)
    report = compute_implementer_coverage(registry, test_dir_with_markers)
    assert isinstance(report, ImplementerCoverageReport)


@pytest.mark.spec("SR-05-004")
def test_compute_counts_protocol_specs_only(
    spec_dir_with_protocol: Path, test_dir_no_markers: Path
) -> None:
    """project-kind specs are not counted in the protocol coverage total."""
    registry = load_registry(spec_dir_with_protocol)
    report = compute_implementer_coverage(registry, test_dir_no_markers)
    assert report.total == 2  # CVG-01-001 and CVG-01-002 only


@pytest.mark.spec("SR-05-004")
def test_compute_counts_foundation_specs(
    tmp_path: Path, test_dir_no_markers: Path
) -> None:
    """foundation specs are guarded with protocol ones (ADR-0134)."""
    data = copy.deepcopy(_PROTOCOL_YAML)
    data["groups"][0]["specs"][2]["kind"] = "foundation"
    data["groups"][0]["specs"][2]["tags"] = ["http"]
    spec_dir = tmp_path / "specs"
    spec_dir.mkdir()
    (spec_dir / "cvg_specs.yaml").write_text(yaml.dump(data))
    report = compute_implementer_coverage(
        load_registry(spec_dir), test_dir_no_markers
    )
    assert report.total == 3
    assert "CVG-01-003" in report.untested


def test_compute_zero_coverage_when_no_markers(
    spec_dir_with_protocol: Path, test_dir_no_markers: Path
) -> None:
    registry = load_registry(spec_dir_with_protocol)
    report = compute_implementer_coverage(registry, test_dir_no_markers)
    assert report.verified == []
    assert report.verified_pct == 0.0


def test_compute_partial_coverage(
    spec_dir_with_protocol: Path, test_dir_with_markers: Path
) -> None:
    """One of two protocol specs is covered — 50% coverage."""
    registry = load_registry(spec_dir_with_protocol)
    report = compute_implementer_coverage(registry, test_dir_with_markers)
    assert report.verified == ["CVG-01-001"]
    assert report.total == 2
    assert report.verified_pct == 50.0


def test_compute_full_coverage(
    spec_dir_with_protocol: Path, test_dir_full_coverage: Path
) -> None:
    registry = load_registry(spec_dir_with_protocol)
    report = compute_implementer_coverage(registry, test_dir_full_coverage)
    assert report.verified == ["CVG-01-001", "CVG-01-002"]
    assert report.total == 2
    assert report.verified_pct == 100.0


def test_compute_untested_lists_missing_ids(
    spec_dir_with_protocol: Path, test_dir_with_markers: Path
) -> None:
    """Untested list contains IDs with no markers."""
    registry = load_registry(spec_dir_with_protocol)
    report = compute_implementer_coverage(registry, test_dir_with_markers)
    assert report.untested == ["CVG-01-002"]


def test_compute_untested_is_sorted(
    spec_dir_with_protocol: Path, test_dir_no_markers: Path
) -> None:
    registry = load_registry(spec_dir_with_protocol)
    report = compute_implementer_coverage(registry, test_dir_no_markers)
    assert report.untested == ["CVG-01-001", "CVG-01-002"]


@pytest.mark.spec_corpus
@pytest.mark.spec("SR-05-005")
def test_compute_real_registry_has_nonzero_coverage(
    real_registry: SpecRegistry,
) -> None:
    """Smoke test: real registry + real test suite have at least one covered spec."""
    from vultron.metadata.specs.registry import find_repo_root

    repo_root = find_repo_root()
    report = compute_implementer_coverage(real_registry, repo_root / "test")
    assert report.verified, (
        "No protocol or foundation specs are covered — @pytest.mark.spec markers may "
        "have been stripped from the test suite."
    )


# ---------------------------------------------------------------------------
# main() CLI entry point
# ---------------------------------------------------------------------------


def test_main_prints_coverage_summary(
    spec_dir_with_protocol: Path,
    test_dir_with_markers: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """main() prints the coverage summary line for explicit spec_dir + test_dir."""
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "spec-coverage",
            str(spec_dir_with_protocol),
            str(test_dir_with_markers),
        ],
    )
    main()
    out = capsys.readouterr().out
    assert "Protocol and foundation spec coverage:" in out
    assert "/2" in out  # 2 protocol specs total


def test_main_lists_untested_ids(
    spec_dir_with_protocol: Path,
    test_dir_with_markers: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """main() lists untested IDs when coverage is partial."""
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "spec-coverage",
            str(spec_dir_with_protocol),
            str(test_dir_with_markers),
        ],
    )
    main()
    out = capsys.readouterr().out
    assert (
        "Untested protocol and foundation requirements (1):\n  CVG-01-002"
        in out
    )


def test_main_no_untested_section_when_fully_covered(
    spec_dir_with_protocol: Path,
    test_dir_full_coverage: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """main() omits every held and untested section when all are verified."""
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "spec-coverage",
            str(spec_dir_with_protocol),
            str(test_dir_full_coverage),
        ],
    )
    main()
    out = capsys.readouterr().out
    assert (
        "Protocol and foundation spec coverage: 2/2 verified (100.0%)" in out
    )
    assert "Untested" not in out
    assert "xfail-only protocol" not in out
    assert "Partly-met protocol" not in out


# ---------------------------------------------------------------------------
# Coverage states: verified, xfail-only, untested (SR-05-017)
# ---------------------------------------------------------------------------


def _protocol_specs(tmp_path: Path, count: int) -> Path:
    """A spec directory holding protocol requirements CVG-01-001 to -<count>."""
    data = {
        "id": "CVG",
        "title": "Coverage State Specs",
        "description": "Protocol requirements for the coverage-state tests",
        "scope": ["production"],
        "groups": [
            {
                "id": "CVG-01",
                "title": "Protocol Group",
                "specs": [
                    {
                        "id": f"CVG-01-{n:03d}",
                        "priority": "MUST",
                        "kind": "protocol",
                        "statement": f"CVG-01-{n:03d} MUST hold.",
                        "rationale": "Because testing.",
                    }
                    for n in range(1, count + 1)
                ],
            }
        ],
    }
    spec_dir = tmp_path / "specs"
    spec_dir.mkdir(exist_ok=True)
    (spec_dir / "cvg_specs.yaml").write_text(yaml.dump(data))
    return spec_dir


def _states(
    tmp_path: Path, count: int, **files: Any
) -> dict[str, CoverageState]:
    """Each requirement's state for test files *files* (name -> source)."""
    test_dir = tmp_path / "test"
    test_dir.mkdir()
    for name, source in files.items():
        (test_dir / f"{name}.py").write_text(source)
    report = compute_implementer_coverage(
        load_registry(_protocol_specs(tmp_path, count)), test_dir
    )
    return {r.id: r.state for r in report.requirements}


@pytest.mark.spec("SR-05-017")
class TestCoverageStates:
    def test_a_direct_strict_xfail_alone_is_xfail_only(
        self, tmp_path: Path
    ) -> None:
        states = _states(
            tmp_path,
            1,
            test_a=(
                "import pytest\n"
                "@pytest.mark.spec('CVG-01-001')\n"
                "@pytest.mark.xfail(strict=True, reason='not built')\n"
                "def test_a(): pass\n"
            ),
        )
        assert states == {"CVG-01-001": _X}

    def test_a_skip_or_an_empty_parameter_list_alone_is_xfail_only(
        self, tmp_path: Path
    ) -> None:
        states = _states(
            tmp_path,
            2,
            test_a=(
                "import pytest\n"
                "@pytest.mark.spec('CVG-01-001')\n"
                "@pytest.mark.skip(reason='not run')\n"
                "def test_a(): pass\n"
                "@pytest.mark.spec('CVG-01-002')\n"
                "@pytest.mark.parametrize('x', [])\n"
                "def test_b(x): pass\n"
            ),
        )
        assert states == {"CVG-01-001": _X, "CVG-01-002": _X}

    def test_a_module_pytestmark_xfail_holds_its_tests(
        self, tmp_path: Path
    ) -> None:
        states = _states(
            tmp_path,
            1,
            test_a=(
                "import pytest\n"
                "pytestmark = pytest.mark.xfail(strict=True, reason='r')\n"
                "@pytest.mark.spec('CVG-01-001')\n"
                "def test_a(): pass\n"
            ),
        )
        assert states == {"CVG-01-001": _X}

    def test_a_class_pytestmark_or_decorator_xfail_holds_its_tests(
        self, tmp_path: Path
    ) -> None:
        states = _states(
            tmp_path,
            2,
            test_a=(
                "import pytest\n"
                "class TestA:\n"
                "    pytestmark = [pytest.mark.spec('CVG-01-001'),\n"
                "                  pytest.mark.xfail(strict=True, reason='r')]\n"
                "    def test_a(self): pass\n"
                "@pytest.mark.xfail(strict=True, reason='r')\n"
                "class TestB:\n"
                "    @pytest.mark.spec('CVG-01-002')\n"
                "    def test_b(self): pass\n"
            ),
        )
        assert states == {"CVG-01-001": _X, "CVG-01-002": _X}

    def test_a_parametrize_mark_xfail_holds_only_its_parameter_set(
        self, tmp_path: Path
    ) -> None:
        states = _states(
            tmp_path,
            3,
            test_a=(
                "import pytest\n"
                "@pytest.mark.parametrize('x', [\n"
                "    pytest.param(1, marks=[pytest.mark.spec('CVG-01-001'),\n"
                "        pytest.mark.xfail(strict=True, reason='r')]),\n"
                "    pytest.param(2, marks=pytest.mark.spec('CVG-01-002')),\n"
                "])\n"
                "def test_a(x): pass\n"
                "@pytest.mark.spec('CVG-01-003')\n"
                "@pytest.mark.parametrize('y', [\n"
                "    pytest.param(1, marks=pytest.mark.xfail(strict=True)),\n"
                "])\n"
                "def test_b(y): pass\n"
            ),
        )
        assert states == {"CVG-01-001": _X, "CVG-01-002": _V, "CVG-01-003": _X}

    def test_a_passing_test_beside_an_xfail_one_is_partly_met(
        self, tmp_path: Path
    ) -> None:
        """A running test and a held one, wherever the xfail sits (#6075)."""
        states = _states(
            tmp_path,
            2,
            test_xfail=(
                "import pytest\n"
                "@pytest.mark.spec('CVG-01-001', 'CVG-01-002')\n"
                "@pytest.mark.xfail(strict=True, reason='r')\n"
                "def test_a(): pass\n"
            ),
            test_runs=(
                "import pytest\n"
                "@pytest.mark.spec('CVG-01-001')\n"
                "def test_b(): pass\n"
                "@pytest.mark.spec('CVG-01-002')\n"
                "@pytest.mark.parametrize('x', [\n"
                "    pytest.param(1, marks=pytest.mark.xfail(strict=True)),\n"
                "    2,\n"
                "])\n"
                "def test_c(x): pass\n"
            ),
        )
        assert states == {"CVG-01-001": _P, "CVG-01-002": _P}

    def test_a_passing_test_beside_a_skipped_one_is_partly_met(
        self, tmp_path: Path
    ) -> None:
        """A skip holds its test as a strict ``xfail`` does."""
        states = _states(
            tmp_path,
            2,
            test_a=(
                "import pytest\n"
                "@pytest.mark.spec('CVG-01-001', 'CVG-01-002')\n"
                "def test_runs(): pass\n"
                "@pytest.mark.spec('CVG-01-001')\n"
                "@pytest.mark.skip(reason='not run')\n"
                "def test_skipped(): pass\n"
            ),
        )
        assert states == {"CVG-01-001": _P, "CVG-01-002": _V}

    def test_a_marker_the_reader_cannot_place_stays_verified(
        self, tmp_path: Path
    ) -> None:
        """A marker outside a module- or class-level test keeps its old count."""
        states = _states(
            tmp_path,
            1,
            test_a=(
                "import pytest\n"
                "def make():\n"
                "    @pytest.mark.spec('CVG-01-001')\n"
                "    def test_inner(): pass\n"
                "    return test_inner\n"
            ),
        )
        assert states == {"CVG-01-001": _V}

    def test_an_unplaced_marker_beside_a_placed_xfail_is_partly_met(
        self, tmp_path: Path
    ) -> None:
        """A test the reader cannot place still runs, beside the held one."""
        states = _states(
            tmp_path,
            1,
            test_a=(
                "import pytest\n"
                "@pytest.mark.spec('CVG-01-001')\n"
                "@pytest.mark.xfail(strict=True, reason='r')\n"
                "def test_gap(): pass\n"
                "def make():\n"
                "    @pytest.mark.spec('CVG-01-001')\n"
                "    def test_inner(): pass\n"
                "    return test_inner\n"
            ),
        )
        assert states == {"CVG-01-001": _P}

    @pytest.mark.spec("SR-05-005")
    def test_a_marker_in_a_string_does_not_cover_a_requirement(
        self, tmp_path: Path
    ) -> None:
        """A fixture writing marker text leaves its requirement untested."""
        source = (
            "def test_writes(tmp_path):\n"
            '    (tmp_path / "t.py").write_text("@pytest.mark.spec(\'CVG-01-001\')")\n'
        )
        states = _states(tmp_path, 1, test_a=source)
        assert states == {"CVG-01-001": _U}
        assert uncovered_implementer_ids(tmp_path) == {"CVG-01-001"}
        assert uncovered_implementer_ids(tmp_path, test_sources=[source]) == {
            "CVG-01-001"
        }

    @pytest.mark.spec("SR-05-005")
    def test_the_growth_guard_set_is_the_untested_set(
        self, tmp_path: Path
    ) -> None:
        """An xfail-only requirement has a marker, so the guard ignores it."""
        source = (
            "import pytest\n"
            "@pytest.mark.spec('CVG-01-001')\n"
            "@pytest.mark.xfail(strict=True, reason='r')\n"
            "def test_a(): pass\n"
            "@pytest.mark.spec('CVG-01-002')\n"
            "def test_b(): pass\n"
        )
        states = _states(tmp_path, 3, test_a=source)
        assert states == {"CVG-01-001": _X, "CVG-01-002": _V, "CVG-01-003": _U}
        assert uncovered_implementer_ids(tmp_path) == {"CVG-01-003"}
        assert uncovered_implementer_ids(tmp_path, test_sources=[source]) == {
            "CVG-01-003"
        }


# ---------------------------------------------------------------------------
# JSON output (SR-05-018)
# ---------------------------------------------------------------------------

_JSON_TESTS = (
    "import pytest\n"
    "_TRACKED = 'Tracked by #4242 (source #4241).'\n"
    "@pytest.mark.spec('CVG-01-001')\n"
    "@pytest.mark.xfail(strict=True, reason=f'CVG-01-001: not built. {_TRACKED}')\n"
    "def test_gap(): pass\n"
    "class TestBuilt:\n"
    "    @pytest.mark.spec('CVG-01-002')\n"
    "    def test_built(self): pass\n"
    "    @pytest.mark.spec('CVG-01-002')\n"
    "    @pytest.mark.xfail(strict=True, reason='CVG-01-002: one edge. See #7.')\n"
    "    def test_edge(self): pass\n"
    "@pytest.mark.spec('CVG-01-004')\n"
    "def test_verified(): pass\n"
)


@pytest.mark.spec("SR-05-018")
class TestJsonOutput:
    def _run(self, tmp_path: Path, monkeypatch: MonkeyPatch, out: Path) -> str:
        spec_dir = _protocol_specs(tmp_path, 4)
        test_dir = tmp_path / "test"
        test_dir.mkdir(exist_ok=True)
        (test_dir / "test_json.py").write_text(_JSON_TESTS)
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "spec-coverage",
                str(spec_dir),
                str(test_dir),
                "--json",
                str(out),
            ],
        )
        main()
        return out.read_text(encoding="utf-8")

    def test_each_requirement_has_its_state_and_xfail_reasons(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        doc = json.loads(
            self._run(tmp_path, monkeypatch, tmp_path / "coverage.json")
        )
        by_id = {r["id"]: r for r in doc["requirements"]}

        assert by_id["CVG-01-001"] == {
            "id": "CVG-01-001",
            "kind": "protocol",
            "statement": "CVG-01-001 MUST hold.",
            "state": "xfail_only",
            "xfail_tests": [
                {
                    "test": "test/test_json.py::test_gap",
                    "reason": "CVG-01-001: not built. "
                    "Tracked by #4242 (source #4241).",
                    "issues": [4241, 4242],
                }
            ],
        }
        assert by_id["CVG-01-002"]["state"] == "partly_met"
        assert by_id["CVG-01-002"]["xfail_tests"] == [
            {
                "test": "test/test_json.py::TestBuilt::test_edge",
                "reason": "CVG-01-002: one edge. See #7.",
                "issues": [7],
            }
        ]
        assert by_id["CVG-01-003"]["state"] == "untested"
        assert by_id["CVG-01-003"]["xfail_tests"] == []
        assert by_id["CVG-01-004"]["state"] == "verified"
        assert by_id["CVG-01-004"]["xfail_tests"] == []
        assert doc["summary"] == {
            "total": 4,
            "verified": 1,
            "partly_met": 1,
            "xfail_only": 1,
            "untested": 1,
            "verified_pct": 25.0,
        }
        out = capsys.readouterr().out
        assert "1/4 verified (25.0%)" in out
        assert "  partly met: 1\n" in out
        # The known-gaps page's order: xfail-only, partly met, untested.
        assert (
            out.index("xfail-only protocol")
            < out.index("Partly-met protocol")
            < out.index("Untested protocol")
        )
        assert (
            "Partly-met protocol and foundation requirements (1):\n"
            "  CVG-01-002\n"
            "      CVG-01-002: one edge. See #7.\n"
        ) in out
        assert (
            "xfail-only protocol and foundation requirements (1):\n"
            "  CVG-01-001\n"
            "      CVG-01-001: not built. Tracked by #4242 (source #4241).\n"
        ) in out

    def test_the_same_tree_writes_the_same_bytes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        first = self._run(tmp_path, monkeypatch, tmp_path / "a.json")
        assert first == self._run(tmp_path, monkeypatch, tmp_path / "b.json")

    def test_xfails_sort_by_test_then_reason_with_none_first(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        spec_dir = _protocol_specs(tmp_path, 1)
        test_dir = tmp_path / "test"
        test_dir.mkdir()
        (test_dir / "test_order.py").write_text(
            "import pytest\n"
            "@pytest.mark.spec('CVG-01-001')\n"
            "@pytest.mark.xfail(strict=True, reason='')\n"
            "@pytest.mark.xfail(strict=True, reason='b')\n"
            "@pytest.mark.xfail(strict=True)\n"
            "def test_a(): pass\n"
        )
        out = tmp_path / "order.json"
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "spec-coverage",
                str(spec_dir),
                str(test_dir),
                "--json",
                str(out),
            ],
        )
        main()
        doc = json.loads(out.read_text(encoding="utf-8"))
        reasons = [t["reason"] for t in doc["requirements"][0]["xfail_tests"]]
        assert reasons == [None, "", "b"]
        assert "      (no reason)\n" in capsys.readouterr().out

    def test_without_json_no_file_is_written(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        spec_dir = _protocol_specs(tmp_path, 1)
        monkeypatch.setattr(
            sys, "argv", ["spec-coverage", str(spec_dir), str(tmp_path)]
        )
        main()
        assert not list(tmp_path.glob("*.json"))
