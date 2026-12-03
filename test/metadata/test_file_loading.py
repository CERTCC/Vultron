"""Tests for the shared loader failure attribution in ``file_loading.py``.

Requirements: MS-17-001 through MS-17-004, SR-03-009, NF-03-006. The spec
registry's adoption (SR-03-008, SR-04-002) is tested in
``test/metadata/specs/test_registry_attribution.py``, where synthetic spec IDs
are allowed.

Each adopting loader gets a parse failure and a validation failure, and every
assertion checks the raised error names the offending file — the property the
hand-written copies each got differently, or not at all.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import BaseModel, ValidationError

from test.support.signatures import signature_of
from vultron.metadata.adr.index_gen import generate_index
from vultron.metadata.adr.loader import load_adr_registry
from vultron.metadata.file_loading import (
    SAFE_LOADER,
    FailureCollector,
    MetadataLoadError,
    MetadataLoadErrors,
    YamlLoader,
    display_path,
    load_frontmatter,
    load_yaml,
    loads_frontmatter,
    loads_yaml,
    validate,
    yaml_node_positions,
)
from vultron.metadata.history.cli.entry import _validate_frontmatter
from vultron.metadata.history.incoming import validate_incoming_learnings
from vultron.metadata.history.readme_gen import _parse_entry
from vultron.metadata.notes.loader import load_notes_registry

# ``statement: a: b`` — the unquoted ": " inside a plain scalar, the most
# common way this fault is introduced while editing spec prose (#3324 AC-2).
_UNQUOTED_COLON = "statement: the actor: sends it\n"


class _Model(BaseModel):
    title: str
    count: int


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# The helper itself
# ---------------------------------------------------------------------------


@pytest.mark.spec("MS-17-004")
class TestExceptionContract:
    def test_error_is_a_value_error(self) -> None:
        assert issubclass(MetadataLoadError, ValueError)
        assert issubclass(MetadataLoadErrors, ValueError)

    def test_documented_guard_catches_a_parse_failure(
        self, tmp_path: Path
    ) -> None:
        path = _write(tmp_path / "x.yaml", "a: 1\n" + _UNQUOTED_COLON)

        try:
            load_yaml(path)
        except (ValidationError, ValueError) as exc:
            caught: Exception = exc
        else:  # pragma: no cover - the assertion below reports it
            pytest.fail("parse failure was not raised")

        assert isinstance(caught, MetadataLoadError)

    def test_error_is_not_the_protocol_hierarchy(self) -> None:
        from vultron.errors import VultronError

        assert not issubclass(MetadataLoadError, VultronError)


class TestDefaultLoader:
    def test_is_libyaml_when_the_wheel_ships_it(self) -> None:
        assert SAFE_LOADER is getattr(yaml, "CSafeLoader", yaml.SafeLoader)

    @pytest.mark.parametrize("parse", [load_yaml, loads_yaml])
    def test_parsers_take_the_fast_path_by_default(
        self, parse: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        default = signature_of(parse).parameters["loader"].default
        used = []
        real_load = yaml.load

        def spy(source: str, Loader: YamlLoader) -> object:
            used.append(Loader)
            return real_load(source, Loader=Loader)

        monkeypatch.setattr(yaml, "load", spy)

        assert default is None
        assert loads_yaml("a: 1\n", Path("x.yaml")) == {"a": 1}
        assert used == [SAFE_LOADER]

    @pytest.mark.parametrize(
        "text",
        ['a: "\\q"\n', "a:\n\tb: 1\n", "a: [1,\n", "a: *nope\n", "a: `b`\n"],
        ids=[
            "bad-escape",
            "tab",
            "unclosed-flow",
            "undefined-alias",
            "backtick",
        ],
    )
    def test_default_faults_read_as_the_python_parser_reports_them(
        self, tmp_path: Path, text: str
    ) -> None:
        """A libyaml default must not move a column or drop a hint (#5483)."""
        path = _write(tmp_path / "x.yaml", text)
        reported = []
        for loader in (None, yaml.SafeLoader):
            with pytest.raises(MetadataLoadError) as info:
                load_yaml(path, root=tmp_path, loader=loader)
            with pytest.raises(MetadataLoadError) as text_info:
                loads_yaml(text, Path("x.yaml"), loader=loader)
            reported.append((str(info.value), str(text_info.value)))

        assert reported[0] == reported[1]

    def test_default_keeps_the_tab_hint(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "x.yaml", "a:\n\tb: 1\n")

        with pytest.raises(MetadataLoadError) as info:
            load_yaml(path, root=tmp_path)

        assert "(hint: YAML indentation must use spaces, not tabs)" in str(
            info.value
        )


@pytest.mark.spec("MS-17-001")
class TestYamlAttribution:
    @pytest.mark.parametrize(
        "loader", [yaml.SafeLoader, SAFE_LOADER], ids=["python", "default"]
    )
    def test_names_path_line_and_column(
        self, tmp_path: Path, loader: type[SAFE_LOADER | yaml.SafeLoader]
    ) -> None:
        path = _write(
            tmp_path / "specs" / "x.yaml", "a: 1\n" + _UNQUOTED_COLON
        )

        with pytest.raises(MetadataLoadError) as info:
            load_yaml(path, root=tmp_path, loader=loader)

        err = info.value
        assert err.path == "specs/x.yaml"
        assert (err.line, err.column) == (2, 21)
        assert str(err).startswith("specs/x.yaml:2:21 — YAML parse error:")

    @pytest.mark.spec("MS-17-002")
    @pytest.mark.parametrize(
        "loader", [None, yaml.SafeLoader], ids=["default", "python"]
    )
    def test_an_impossible_date_is_attributed_not_raised_raw(
        self, tmp_path: Path, loader: type[yaml.SafeLoader] | None
    ) -> None:
        """PyYAML builds ``2026-13-45`` as a date and raises a bare ValueError."""
        path = _write(tmp_path / "specs" / "x.yaml", "when: 2026-13-45\n")

        with pytest.raises(MetadataLoadError) as from_file:
            load_yaml(path, root=tmp_path, loader=loader)
        with pytest.raises(MetadataLoadError) as from_text:
            loads_yaml("when: 2026-13-45\n", Path("v1:x.yaml"), loader=loader)

        assert str(from_file.value).startswith(
            "specs/x.yaml — YAML parse error"
        )
        assert "month must be in 1..12" in str(from_file.value)
        assert from_text.value.path == "v1:x.yaml"

    def test_no_unicode_string_marker(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "x.yaml", "a: 1\n" + _UNQUOTED_COLON)

        with pytest.raises(MetadataLoadError) as info:
            load_yaml(path)

        assert "<unicode string>" not in str(info.value)
        assert "<file>" not in str(info.value)

    @pytest.mark.parametrize(
        "loader",
        [yaml.SafeLoader, SAFE_LOADER],
        ids=["python", "libyaml"],
    )
    def test_unquoted_colon_gets_the_quoting_hint(
        self, tmp_path: Path, loader: type[SAFE_LOADER | yaml.SafeLoader]
    ) -> None:
        """Both parsers word this fault differently; both get the hint."""
        path = _write(tmp_path / "x.yaml", "a: 1\n" + _UNQUOTED_COLON)

        with pytest.raises(MetadataLoadError) as info:
            load_yaml(path, loader=loader)

        assert 'containing ": " must be quoted' in str(info.value)

    @pytest.mark.parametrize(
        ("loader", "text"),
        [
            (yaml.SafeLoader, "a:\n\tb: 1\n"),
            (
                SAFE_LOADER,
                "a: 1\nb:\n  c: 1\n\td: 2\n",
            ),
        ],
        ids=["python", "libyaml"],
    )
    def test_tab_indentation_gets_the_tab_hint(
        self,
        tmp_path: Path,
        loader: type[SAFE_LOADER | yaml.SafeLoader],
        text: str,
    ) -> None:
        path = _write(tmp_path / "x.yaml", text)

        with pytest.raises(MetadataLoadError, match="spaces, not tabs"):
            load_yaml(path, loader=loader)

    def test_unlisted_problem_gets_no_hint(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "x.yaml", "a: [1, 2\n")

        with pytest.raises(MetadataLoadError) as info:
            load_yaml(path)

        assert "hint" not in str(info.value)

    def test_undecodable_file_is_attributed(self, tmp_path: Path) -> None:
        path = tmp_path / "x.yaml"
        path.write_bytes(b"a: \xff\n")

        with pytest.raises(MetadataLoadError, match=r"x\.yaml — not valid"):
            load_yaml(path)

    def test_missing_file_is_not_swallowed(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_yaml(tmp_path / "absent.yaml")

    def test_text_form_names_the_shown_path(self) -> None:
        shown = Path("origin/main:specs/x.yaml")

        with pytest.raises(MetadataLoadError) as info:
            loads_yaml("a: 1\n" + _UNQUOTED_COLON, shown)

        assert str(info.value).startswith(
            "origin/main:specs/x.yaml:2:21 — YAML parse error:"
        )
        assert 'containing ": " must be quoted' in str(info.value)

    def test_text_form_parses_valid_text(self) -> None:
        assert loads_yaml("a: 1\n", Path("HEAD:x.yaml")) == {"a": 1}

    def test_text_form_line_offset_places_block_fault_in_file(self) -> None:
        """A block cut from line 11 of a note reports its file line."""
        with pytest.raises(MetadataLoadError) as info:
            loads_yaml(
                "a: 1\n" + _UNQUOTED_COLON, Path("note.md"), line_offset=10
            )

        assert info.value.line == 12


@pytest.mark.spec("MS-17-001")
class TestFrontmatterAttribution:
    def test_line_is_file_relative(self, tmp_path: Path) -> None:
        """The mark is counted from the file's first line, fence included."""
        path = _write(
            tmp_path / "n.md", "---\ntitle: ok\n" + _UNQUOTED_COLON + "---\n"
        )

        with pytest.raises(MetadataLoadError) as info:
            load_frontmatter(path, root=tmp_path)

        assert info.value.line == 3
        assert str(info.value).startswith(
            "n.md:3:21 — malformed YAML frontmatter:"
        )

    @pytest.mark.parametrize("blank", [1, 2], ids=["one", "two"])
    def test_blank_lines_after_the_fence_are_counted(
        self, tmp_path: Path, blank: int
    ) -> None:
        """The fence pattern swallows them; the line must not move up."""
        path = _write(
            tmp_path / "n.md",
            "---\n" + "\n" * blank + _UNQUOTED_COLON + "---\n",
        )

        with pytest.raises(MetadataLoadError) as info:
            load_frontmatter(path, root=tmp_path)

        assert info.value.line == 2 + blank

    def test_json_block_is_attributed(self, tmp_path: Path) -> None:
        """A ``{`` first line selects python-frontmatter's JSON handler."""
        path = _write(tmp_path / "n.md", '{\n"title": \n}\nbody\n')

        with pytest.raises(MetadataLoadError) as info:
            load_frontmatter(path, root=tmp_path)

        assert str(info.value).startswith("n.md:3:1 — malformed frontmatter:")

    def test_no_path_form_carries_position_only(self) -> None:
        with pytest.raises(MetadataLoadError) as info:
            loads_frontmatter("---\ntitle: ok\n" + _UNQUOTED_COLON + "---\n")

        assert info.value.path is None
        assert info.value.location is None
        assert str(info.value).startswith("malformed YAML frontmatter:")
        assert "<unicode string>" not in str(info.value)

    @pytest.mark.parametrize(
        ("block", "kind"),
        [("- a\n- b\n", "list"), ("just a scalar\n", "str")],
        ids=["list", "scalar"],
    )
    def test_non_mapping_block_is_malformed(
        self, tmp_path: Path, block: str, kind: str
    ) -> None:
        """python-frontmatter alone would return empty metadata here."""
        path = _write(tmp_path / "n.md", "---\n" + block + "---\nbody\n")

        with pytest.raises(MetadataLoadError) as info:
            load_frontmatter(path, root=tmp_path)

        assert str(info.value).startswith(
            f"n.md:1 — malformed YAML frontmatter: the block is a YAML {kind}"
        )

    def test_non_mapping_block_no_path_form(self) -> None:
        with pytest.raises(MetadataLoadError, match="not a mapping"):
            loads_frontmatter("---\n- a\n---\nbody\n")

    @pytest.mark.parametrize(
        "text",
        ["---\n---\nbody\n", "no block\n", "intro\n\n---\n\n- a\n---\nrest\n"],
        ids=["empty-block", "no-block", "horizontal-rule"],
    )
    def test_absent_or_empty_block_is_empty_metadata(self, text: str) -> None:
        post = loads_frontmatter(text)

        assert post.metadata == {}


@pytest.mark.spec("MS-17-001")
class TestValidateAttribution:
    def test_names_the_file_and_every_field(self, tmp_path: Path) -> None:
        with pytest.raises(MetadataLoadError) as info:
            validate(
                _Model, {"count": "x"}, path=tmp_path / "m.md", root=tmp_path
            )

        message = str(info.value)
        assert message.startswith("m.md — ")
        assert "title: Field required" in message
        assert "count:" in message
        assert "_Model" not in message

    def test_prefix_is_kept(self) -> None:
        with pytest.raises(MetadataLoadError, match=r"^invalid thing: title"):
            validate(_Model, {"count": 1}, prefix="invalid thing")

    def test_key_lines_locate_the_failing_key(self, tmp_path: Path) -> None:
        with pytest.raises(MetadataLoadError) as info:
            validate(
                _Model,
                {"title": "t", "count": "x"},
                path=tmp_path / "m.md",
                root=tmp_path,
                key_lines={"title": 2, "count": 3},
            )

        assert info.value.location == "m.md:3"

    def test_positions_locate_the_failing_node(self, tmp_path: Path) -> None:
        text = (
            "items:\n  - title: t\n    count: 1\n  - title: u\n    count: x\n"
        )

        class _Items(BaseModel):
            items: list[_Model]

        with pytest.raises(MetadataLoadError) as info:
            validate(
                _Items,
                yaml.safe_load(text),
                path=tmp_path / "m.yaml",
                root=tmp_path,
                positions=yaml_node_positions(text),
            )

        assert info.value.location == "m.yaml:5:5"

    def test_positions_win_over_key_lines(self, tmp_path: Path) -> None:
        text = "title: t\ncount: x\n"
        with pytest.raises(MetadataLoadError) as info:
            validate(
                _Model,
                yaml.safe_load(text),
                path=tmp_path / "m.yaml",
                root=tmp_path,
                key_lines={"count": 9},
                positions=yaml_node_positions(text),
            )

        assert info.value.location == "m.yaml:2:1"

    def test_valid_data_round_trips(self) -> None:
        assert validate(_Model, {"title": "t", "count": 1}).count == 1


class TestYamlNodePositions:
    def test_keys_and_items_are_located(self) -> None:
        positions = yaml_node_positions("a:\n  - x: 1\n  - y\nb: 2\n")

        assert positions[("a",)] == (1, 1)
        assert positions[("a", 0)] == (2, 5)
        assert positions[("a", 0, "x")] == (2, 5)
        assert positions[("a", 1)] == (3, 5)
        assert positions[("b",)] == (4, 1)

    def test_columns_count_characters_not_bytes(self) -> None:
        """libyaml composes from UTF-8 bytes; its marks still count text."""
        positions = yaml_node_positions("é: 1\nb:\n  - 日本: x\n    c: 1\n")

        assert positions[("b", 0, "c")] == (4, 5)
        assert positions == {
            ("é",): (1, 1),
            ("b",): (2, 1),
            ("b", 0): (3, 5),
            ("b", 0, "日本"): (3, 5),
            ("b", 0, "c"): (4, 5),
        }

    def test_text_that_does_not_compose_has_no_positions(self) -> None:
        assert yaml_node_positions("a: [\n") == {}


class TestDisplayPath:
    def test_relative_under_root(self, tmp_path: Path) -> None:
        assert display_path(tmp_path / "a" / "b.md", tmp_path) == "a/b.md"

    def test_outside_root_shown_as_given(self, tmp_path: Path) -> None:
        outside = Path("/elsewhere/b.md")
        assert display_path(outside, tmp_path) == str(outside)


@pytest.mark.spec("SR-03-011")
@pytest.mark.spec("SR-03-009")
class TestFailureCollector:
    def test_collects_every_failure_as_structured_data(self) -> None:
        collector = FailureCollector()
        for name in ("a.md", "b.md"):
            with collector.attempt():
                raise MetadataLoadError("bad", path=name)

        with pytest.raises(MetadataLoadErrors) as info:
            collector.raise_if_any(summary="2 bad:", footer="fix them")

        assert [f.path for f in info.value.failures] == ["a.md", "b.md"]
        assert (
            str(info.value) == "2 bad:\n  a.md — bad\n  b.md — bad\n\nfix them"
        )

    def test_no_failures_raises_nothing(self) -> None:
        FailureCollector().raise_if_any()

    def test_other_exceptions_are_not_absorbed(self) -> None:
        """Only attributed failures are collected; a bug still surfaces."""
        collector = FailureCollector()
        with pytest.raises(KeyError):
            with collector.attempt():
                raise KeyError("loader bug")


# ---------------------------------------------------------------------------
# Adopting loaders
# ---------------------------------------------------------------------------


@pytest.mark.spec("NF-03-006")
class TestNotesLoader:
    @pytest.mark.spec("NF-03-008")
    def test_parse_fault_names_the_file(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "notes" / "n.md", "---\n" + _UNQUOTED_COLON + "---\n"
        )

        with pytest.raises(ValueError, match=r"^notes/n\.md:2:"):
            load_notes_registry(tmp_path)

    def test_invalid_status_names_the_file(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "notes" / "n.md", "---\ntitle: T\nstatus: wip\n---\n"
        )

        with pytest.raises(ValueError, match=r"^notes/n\.md — status"):
            load_notes_registry(tmp_path)

    def test_missing_frontmatter_names_the_file(self, tmp_path: Path) -> None:
        _write(tmp_path / "notes" / "n.md", "# no frontmatter\n")

        with pytest.raises(ValueError, match=r"^notes/n\.md — missing"):
            load_notes_registry(tmp_path)


_ADR = """\
---
title: T
status: accepted
created: 2020-01-01
updated: 2020-01-01
revision: 1
date: 2026-01-01
---
# ADR-0001 T
"""


@pytest.mark.spec("MS-17-001")
class TestAdrLoaders:
    def test_parse_fault_names_the_file(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "docs" / "adr" / "0001-t.md",
            "---\n" + _UNQUOTED_COLON + "---\n",
        )

        with pytest.raises(ValueError, match=r"^docs/adr/0001-t\.md:2:"):
            load_adr_registry(tmp_path)

    def test_invalid_status_names_the_file(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "docs" / "adr" / "0001-t.md",
            _ADR.replace("status: accepted", "status: maybe"),
        )

        with pytest.raises(ValueError, match=r"^docs/adr/0001-t\.md — status"):
            load_adr_registry(tmp_path)

    def test_index_generator_names_the_file(self, tmp_path: Path) -> None:
        """``index_gen`` validated with a bare ``model_validate`` before."""
        _write(tmp_path / "docs" / "adr" / "index.md", "# ADRs\n")
        _write(
            tmp_path / "docs" / "adr" / "0001-t.md",
            _ADR.replace("status: accepted", "status: maybe"),
        )

        with pytest.raises(ValueError, match=r"^docs/adr/0001-t\.md — status"):
            generate_index(tmp_path)


_ENTRY = """\
---
title: T
type: implementation
timestamp: "2026-09-01T00:00:00Z"
source: ISSUE-1
---
body
"""


@pytest.mark.spec("MS-17-001")
class TestHistoryLoaders:
    def test_readme_entry_parse_fault_names_the_file(
        self, tmp_path: Path
    ) -> None:
        path = _write(tmp_path / "e.md", "---\n" + _UNQUOTED_COLON + "---\n")

        with pytest.raises(ValueError, match=r"e\.md:2:\d+ — malformed YAML"):
            _parse_entry(path)

    def test_readme_entry_invalid_field_names_the_file(
        self, tmp_path: Path
    ) -> None:
        path = _write(tmp_path / "e.md", _ENTRY.replace("ISSUE-1", ""))

        with pytest.raises(
            ValueError, match=r"e\.md — invalid history frontmatter: source"
        ):
            _parse_entry(path)

    def test_readme_entry_is_shown_relative_to_its_checkout(
        self, tmp_path: Path
    ) -> None:
        """Callers pass absolute month directories (MS-17-001)."""
        (tmp_path / "pyproject.toml").write_text("")
        path = _write(
            tmp_path / "plan" / "history" / "2609" / "e.md",
            _ENTRY.replace("ISSUE-1", ""),
        )

        with pytest.raises(MetadataLoadError) as info:
            _parse_entry(path)

        assert info.value.path == "plan/history/2609/e.md"

    def test_cli_no_path_form(self) -> None:
        with pytest.raises(MetadataLoadError) as info:
            _validate_frontmatter("---\n" + _UNQUOTED_COLON + "---\n")

        assert isinstance(info.value, MetadataLoadError)
        assert info.value.path is None
        assert "<unicode string>" not in str(info.value)

    def test_cli_invalid_field(self) -> None:
        with pytest.raises(ValueError, match=r"^invalid history frontmatter"):
            _validate_frontmatter(_ENTRY.replace("ISSUE-1", ""))

    def test_incoming_collects_parse_and_validation_faults(
        self, tmp_path: Path
    ) -> None:
        learnings = tmp_path / "plan" / "incoming" / "learnings"
        _write(learnings / "a.md", "---\n" + _UNQUOTED_COLON + "---\n")
        _write(learnings / "b.md", _ENTRY.replace("ISSUE-1", ""))

        with pytest.raises(MetadataLoadErrors) as info:
            validate_incoming_learnings(tmp_path)

        assert [f.path for f in info.value.failures] == [
            "plan/incoming/learnings/a.md",
            "plan/incoming/learnings/b.md",
        ]
        assert "Common fixes" in str(info.value)

    def test_incoming_collects_past_a_json_block(self, tmp_path: Path) -> None:
        """A JSON decode fault is collected, not raised past the others."""
        learnings = tmp_path / "plan" / "incoming" / "learnings"
        _write(learnings / "a.md", '{\n"title": \n}\n')
        _write(learnings / "b.md", "---\n" + _UNQUOTED_COLON + "---\n")

        with pytest.raises(MetadataLoadErrors) as info:
            validate_incoming_learnings(tmp_path)

        assert [f.path for f in info.value.failures] == [
            "plan/incoming/learnings/a.md",
            "plan/incoming/learnings/b.md",
        ]
        assert "Common fixes" in str(info.value)
