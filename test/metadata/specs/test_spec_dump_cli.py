"""Tests for the ``spec-dump`` selection flags, ``--index`` and ``--slim``.

Requirements: specs/spec-registry.yaml SR-07-007 through SR-07-013.
"""

import ast
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from _pytest.capture import CaptureResult
from _pytest.monkeypatch import MonkeyPatch

import vultron
from vultron.metadata.specs import CROSS_CUTTING_TOPICS
from vultron.metadata.specs.llm_export import (
    to_index_text,
    to_llm_json,
    to_requirements_text,
)
from vultron.metadata.specs.registry import SpecRegistry, load_registry
from vultron.metadata.specs.render import main_llm_json

ARCH_YAML = {
    "id": "ARCH",
    "title": "Architecture",
    "description": "Cross-cutting fixture",
    "scope": ["prototype"],
    "groups": [
        {
            "id": "ARCH-01",
            "title": "Layering",
            "specs": [
                {
                    "id": "ARCH-01-001",
                    "priority": "MUST",
                    "kind": "architecture",
                    "statement": "ARCH-01-001 MUST hold",
                    "rationale": "Because layers.",
                    "tags": ["protocol"],
                },
                {
                    "id": "ARCH-01-002",
                    "priority": "SHOULD",
                    "kind": "architecture",
                    "statement": "ARCH-01-002 SHOULD hold",
                    "rationale": "Because testing.",
                    "relationships": [
                        {"rel_type": "depends_on", "spec_id": "ARCH-01-001"}
                    ],
                },
            ],
        }
    ],
}

CM_YAML = {
    "id": "CM",
    "title": "Case Management",
    "description": "Topic fixture",
    "scope": ["prototype", "production"],
    "groups": [
        {
            "id": "CM-01",
            "title": "Cases",
            "specs": [
                {
                    "id": "CM-01-001",
                    "priority": "MUST",
                    "kind": "protocol",
                    "statement": "CM-01-001 MUST depend on ARCH-01-002",
                    "rationale": "Because testing.",
                    "relationships": [
                        {"rel_type": "depends_on", "spec_id": "ARCH-01-002"}
                    ],
                },
            ],
        },
        {
            "id": "CM-02",
            "title": "Participants",
            "specs": [
                {
                    "id": "CM-02-001",
                    "priority": "MAY",
                    "kind": "protocol",
                    "statement": "CM-02-001 MAY exist",
                    "rationale": "Because testing.",
                    "scope": ["production"],
                },
            ],
        },
    ],
}


@pytest.fixture
def dump_dir(tmp_path: Path) -> Path:
    (tmp_path / "arch.yaml").write_text(yaml.dump(ARCH_YAML))
    (tmp_path / "cm.yaml").write_text(yaml.dump(CM_YAML))
    return tmp_path


@pytest.fixture
def registry(dump_dir: Path) -> SpecRegistry:
    return load_registry(dump_dir)


def _run(
    monkeypatch: MonkeyPatch, capsys: pytest.CaptureFixture[str], *argv: Any
) -> CaptureResult[str]:
    monkeypatch.setattr(sys, "argv", ["spec-dump", *argv])
    main_llm_json()
    return capsys.readouterr()


def _ids(out: str) -> set[str]:
    return {r["id"] for r in json.loads(out)["requirements"]}


def _exit_code(monkeypatch: MonkeyPatch, *argv: Any) -> object:
    monkeypatch.setattr(sys, "argv", ["spec-dump", *argv])
    with pytest.raises(SystemExit) as exc_info:
        main_llm_json()
    return exc_info.value.code


# ---------------------------------------------------------------------------
# Library: multi-topic, groups, union semantics, slim
# ---------------------------------------------------------------------------


class TestToLlmJsonSelection:
    @pytest.mark.spec("SR-07-008")
    def test_topic_accepts_list(self, registry: SpecRegistry) -> None:
        data = json.loads(to_llm_json(registry, topic=["ARCH", "CM"]))
        assert len(data["requirements"]) == 4

    @pytest.mark.spec("SR-07-008")
    def test_topic_accepts_single_string(self, registry: SpecRegistry) -> None:
        data = json.loads(to_llm_json(registry, topic="CM"))
        assert {r["topic"] for r in data["requirements"]} == {"CM"}

    @pytest.mark.spec("SR-07-008")
    def test_groups_filter(self, registry: SpecRegistry) -> None:
        data = json.loads(to_llm_json(registry, groups=["CM-02"]))
        assert {r["id"] for r in data["requirements"]} == {"CM-02-001"}

    @pytest.mark.spec("SR-07-019")
    def test_selectors_are_a_union(self, registry: SpecRegistry) -> None:
        data = json.loads(
            to_llm_json(registry, topic=["ARCH"], spec_ids=["CM-02-001"])
        )
        ids = {r["id"] for r in data["requirements"]}
        assert ids == {"ARCH-01-001", "ARCH-01-002", "CM-02-001"}

    @pytest.mark.spec("SR-07-008")
    def test_attribute_filters_narrow_the_selection(
        self, registry: SpecRegistry
    ) -> None:
        data = json.loads(to_llm_json(registry, topic=["CM"], priority="MUST"))
        assert {r["id"] for r in data["requirements"]} == {"CM-01-001"}

    @pytest.mark.spec("SR-07-008")
    def test_deps_expand_group_selection(self, registry: SpecRegistry) -> None:
        data = json.loads(
            to_llm_json(registry, groups=["CM-01"], include_deps=True)
        )
        ids = {r["id"] for r in data["requirements"]}
        assert ids == {"CM-01-001", "ARCH-01-002", "ARCH-01-001"}


class TestSlim:
    @pytest.mark.spec("SR-07-012")
    def test_slim_records_have_only_core_fields(
        self, registry: SpecRegistry
    ) -> None:
        data = json.loads(to_llm_json(registry, topic=["ARCH"], slim=True))
        for rec in data["requirements"]:
            assert set(rec) <= {"id", "priority", "statement", "note"}

    @pytest.mark.spec("SR-07-012")
    def test_slim_keeps_only_internal_edges(
        self, registry: SpecRegistry
    ) -> None:
        data = json.loads(to_llm_json(registry, topic=["CM"], slim=True))
        # CM-01-001 -> ARCH-01-002 leaves the selection, so it is dropped.
        assert data["edges"] == []
        data = json.loads(to_llm_json(registry, topic=["ARCH"], slim=True))
        assert data["edges"] == [
            {
                "from": "ARCH-01-002",
                "rel_type": "depends_on",
                "to": "ARCH-01-001",
            }
        ]

    @pytest.mark.spec("SR-01-003")
    @pytest.mark.parametrize("slim", [False, True])
    def test_topics_carry_no_file_version(
        self, registry: SpecRegistry, slim: bool
    ) -> None:
        data = json.loads(to_llm_json(registry, topic=["ARCH"], slim=slim))
        assert data["topics"] == [{"id": "ARCH", "title": "Architecture"}]


class TestIndexText:
    @pytest.mark.spec("SR-07-007")
    def test_index_lists_topics_and_groups_with_counts(
        self, registry: SpecRegistry
    ) -> None:
        text = to_index_text(registry)
        lines = text.splitlines()
        assert "ARCH  Architecture  (2 reqs)" in lines
        assert "  ARCH-01  Layering (2)" in lines
        assert "CM  Case Management  (2 reqs)" in lines
        assert "  CM-01  Cases (1)" in lines
        assert "  CM-02  Participants (1)" in lines

    @pytest.mark.spec("SR-07-007")
    def test_index_is_narrowed_by_filters(
        self, registry: SpecRegistry
    ) -> None:
        body = to_index_text(registry, priority="MAY").splitlines()[1:]
        assert body == [
            "CM  Case Management  (1 reqs)",
            "  CM-02  Participants (1)",
        ]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


class TestCli:
    @pytest.mark.spec("SR-07-007")
    def test_index_flag_prints_plain_text(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        out = _run(monkeypatch, capsys, "--index", str(dump_dir)).out
        assert out.startswith("#")
        assert "  CM-02  Participants (1)" in out
        with pytest.raises(json.JSONDecodeError):
            json.loads(out)

    @pytest.mark.spec("SR-07-008")
    def test_topic_flag_comma_list(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        out = _run(
            monkeypatch, capsys, "--topic", "ARCH, CM", str(dump_dir)
        ).out
        assert len(_ids(out)) == 4

    @pytest.mark.spec("SR-07-008")
    def test_group_flag(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        out = _run(monkeypatch, capsys, "--group", "CM-01", str(dump_dir)).out
        assert _ids(out) == {"CM-01-001"}

    @pytest.mark.spec("SR-07-008")
    def test_ids_with_deps(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        out = _run(
            monkeypatch, capsys, "--ids", "CM-01-001", "--deps", str(dump_dir)
        ).out
        assert _ids(out) == {"CM-01-001", "ARCH-01-002", "ARCH-01-001"}

    @pytest.mark.spec("SR-07-009")
    def test_tag_scope_priority_passthrough(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        out = _run(monkeypatch, capsys, "--tag", "protocol", str(dump_dir)).out
        assert _ids(out) == {"ARCH-01-001"}
        out = _run(
            monkeypatch, capsys, "--scope", "production", str(dump_dir)
        ).out
        assert _ids(out) == {"CM-01-001", "CM-02-001"}
        out = _run(monkeypatch, capsys, "--priority", "MAY", str(dump_dir)).out
        assert _ids(out) == {"CM-02-001"}

    @pytest.mark.spec("SR-07-010")
    def test_cross_cutting_unions_with_topic(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        out = _run(monkeypatch, capsys, "--cross-cutting", str(dump_dir)).out
        assert _ids(out) == {"ARCH-01-001", "ARCH-01-002"}
        out = _run(
            monkeypatch,
            capsys,
            "--cross-cutting",
            "--group",
            "CM-02",
            str(dump_dir),
        ).out
        assert _ids(out) == {"ARCH-01-001", "ARCH-01-002", "CM-02-001"}

    @pytest.mark.spec("SR-07-010")
    def test_cross_cutting_constant(self) -> None:
        assert CROSS_CUTTING_TOPICS == ("ARCH", "CS", "TB", "HP", "SL", "EH")

    @pytest.mark.spec("SR-07-020")
    def test_cross_cutting_constant_is_the_only_definition(self) -> None:
        """No other module under ``vultron/`` spells out the topic list."""
        root = Path(vultron.__file__).parent
        topics = list(CROSS_CUTTING_TOPICS)
        definitions = [
            path.relative_to(root).as_posix()
            for path in sorted(root.rglob("*.py"))
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, (ast.Tuple, ast.List))
            and [getattr(e, "value", None) for e in node.elts] == topics
        ]
        assert definitions == ["metadata/specs/llm_export/records.py"]

    @pytest.mark.spec("SR-07-012")
    def test_slim_flag(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        out = _run(
            monkeypatch, capsys, "--slim", "--topic", "CM", str(dump_dir)
        )
        for rec in json.loads(out.out)["requirements"]:
            assert "rationale" not in rec
            assert "group" not in rec

    @pytest.mark.spec("SR-07-011")
    @pytest.mark.parametrize(
        ("flag", "value"),
        [
            ("--topic", "NOPE"),
            ("--group", "CM-99"),
            ("--ids", "CM-01-999"),
            ("--tag", "not-a-tag"),
            ("--scope", "galaxy"),
            ("--priority", "MAYBE"),
        ],
    )
    def test_unknown_selector_values_exit_2(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        flag: str,
        value: str,
    ) -> None:
        assert _exit_code(monkeypatch, flag, value, str(dump_dir)) == 2
        err = capsys.readouterr().err
        assert value in err
        assert "Error" in err

    @pytest.mark.spec("SR-07-011")
    def test_topic_flag_missing_value_exits_2(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        assert _exit_code(monkeypatch, "--topic") == 2
        assert "--topic requires a value" in capsys.readouterr().err

    @pytest.mark.spec("SR-07-021")
    @pytest.mark.spec("SR-07-013")
    def test_unfiltered_dump_warns_on_stderr(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        captured = _run(monkeypatch, capsys, str(dump_dir))
        assert len(_ids(captured.out)) == 4
        err_lines = captured.err.strip().splitlines()
        assert len(err_lines) == 1
        assert "--index" in err_lines[0]

    @pytest.mark.spec("SR-07-021")
    def test_filtered_dump_does_not_warn(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        captured = _run(monkeypatch, capsys, "--topic", "CM", str(dump_dir))
        assert captured.err == ""

    @pytest.mark.spec("SR-07-021")
    def test_index_does_not_warn(
        self,
        dump_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        assert _run(monkeypatch, capsys, "--index", str(dump_dir)).err == ""


# ---------------------------------------------------------------------------
# Text rendering (SR-07-014)
# ---------------------------------------------------------------------------


class TestRequirementsText:
    """JSON output is one line, so any printed load truncated to one token."""

    @pytest.mark.spec("SR-07-014")
    def test_renders_topic_group_and_requirement_lines(
        self, registry: SpecRegistry
    ) -> None:
        out = to_requirements_text(registry, topic="ARCH")
        assert out.splitlines()[1] == "ARCH  Architecture"
        assert "  ARCH-01  Layering" in out
        assert "    ARCH-01-001 MUST  ARCH-01-001 MUST hold" in out
        assert "    ARCH-01-002 SHOULD  ARCH-01-002 SHOULD hold" in out

    @pytest.mark.spec("SR-07-014")
    def test_one_line_per_requirement(self, registry: SpecRegistry) -> None:
        out = to_requirements_text(registry, topic=["ARCH", "CM"])
        assert (
            len([ln for ln in out.splitlines() if ln.startswith("    ")]) == 4
        )
        assert out.startswith("# 4 requirements, statements only.")

    @pytest.mark.spec("SR-07-014")
    def test_wrapped_statement_becomes_one_line(self, tmp_path: Path) -> None:
        """YAML folds long statements; a line per requirement must survive."""
        doc = dict(ARCH_YAML)
        doc["groups"] = [
            {
                "id": "ARCH-01",
                "title": "Layering",
                "specs": [
                    {
                        "id": "ARCH-01-001",
                        "priority": "MUST",
                        "kind": "architecture",
                        "statement": "first line\nsecond line\nthird line",
                        "rationale": "Because testing.",
                    }
                ],
            }
        ]
        (tmp_path / "arch.yaml").write_text(yaml.dump(doc))
        out = to_requirements_text(load_registry(tmp_path), topic="ARCH")
        assert "    ARCH-01-001 MUST  first line second line third line" in out
        assert len(out.splitlines()) == 4

    @pytest.mark.spec("SR-07-014")
    def test_filters_narrow_the_text(self, registry: SpecRegistry) -> None:
        out = to_requirements_text(registry, topic="ARCH", priority="MUST")
        assert "ARCH-01-001" in out
        assert "ARCH-01-002" not in out

    @pytest.mark.spec("SR-07-014")
    @pytest.mark.spec("SR-07-015")
    def test_cli_text_flag(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        dump_dir: Path,
    ) -> None:
        captured = _run(
            monkeypatch, capsys, "--text", "--topic", "CM", str(dump_dir)
        )
        assert captured.out.startswith("# 2 requirements")
        assert "CM-01-001 MUST" in captured.out
        assert not captured.err

    @pytest.mark.spec("SR-07-022")
    def test_cli_text_without_a_selector_exits_2(
        self, monkeypatch: pytest.MonkeyPatch, dump_dir: Path
    ) -> None:
        assert _exit_code(monkeypatch, "--text", str(dump_dir)) == 2

    @pytest.mark.spec("SR-07-023")
    @pytest.mark.parametrize(
        "argv",
        [
            ("--kind", "architecture"),
            ("--priority", "MUST"),
            ("--tag", "protocol"),
        ],
    )
    def test_cli_text_rejects_attribute_filters_alone(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        dump_dir: Path,
        argv: tuple[str, str],
    ) -> None:
        """An attribute filter keeps whole topics: 285 KB, the wall to avoid."""
        code = _exit_code(monkeypatch, "--text", *argv, str(dump_dir))
        assert code == 2
        assert "needs a non-empty selection" in capsys.readouterr().err

    @pytest.mark.spec("SR-07-024")
    @pytest.mark.parametrize("flag", ["--topic", "--group", "--ids"])
    def test_cli_empty_selector_exits_2(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        dump_dir: Path,
        flag: str,
    ) -> None:
        """`--topic ""` printed an empty dump under an unfiltered warning."""
        code = _exit_code(monkeypatch, flag, "", str(dump_dir))
        assert code == 2
        assert "names no values" in capsys.readouterr().err

    @pytest.mark.spec("SR-07-024")
    def test_cli_empty_selector_exits_2_in_text_mode(
        self, monkeypatch: pytest.MonkeyPatch, dump_dir: Path
    ) -> None:
        assert (
            _exit_code(monkeypatch, "--text", "--topic", "", str(dump_dir))
            == 2
        )


# ---------------------------------------------------------------------------
# --kind accepts every SpecKind, including foundation (ADR-0134)
# ---------------------------------------------------------------------------

FOUNDATION_YAML = {
    "id": "FND",
    "title": "Foundation",
    "description": "Rules inherited from the standards beneath Vultron",
    "scope": ["production"],
    "groups": [
        {
            "id": "FND-01",
            "title": "Identifiers",
            "specs": [
                {
                    "id": "FND-01-001",
                    "priority": "MUST",
                    "kind": "foundation",
                    "statement": "Object IDs MUST be treated as opaque URIs.",
                    "rationale": "Because testing.",
                    "tags": ["as2"],
                },
                {
                    "id": "FND-01-002",
                    "priority": "MUST",
                    "kind": "protocol",
                    "statement": "An Accept MUST reference the Offer.",
                    "rationale": "Because testing.",
                },
            ],
        }
    ],
}


def test_cli_kind_filter_selects_foundation(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    dump_dir: Path,
) -> None:
    """`--kind foundation` is a valid filter and keeps only that kind."""
    (dump_dir / "fnd.yaml").write_text(yaml.dump(FOUNDATION_YAML))
    captured = _run(
        monkeypatch,
        capsys,
        "--topic",
        "FND",
        "--kind",
        "foundation",
        str(dump_dir),
    )
    assert _ids(captured.out) == {"FND-01-001"}


@pytest.mark.spec("SR-07-018")
def test_cli_unknown_kind_lists_foundation_as_valid(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    dump_dir: Path,
) -> None:
    code = _exit_code(
        monkeypatch, "--topic", "CM", "--kind", "bogus", str(dump_dir)
    )
    assert code == 2
    assert "foundation" in capsys.readouterr().err
