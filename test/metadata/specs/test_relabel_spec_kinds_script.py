"""Smoke tests for ``scripts/relabel_spec_kinds.py``.

The relabel is line-based YAML surgery, so the property that matters is that
nothing outside the targeted lines changes. Each fixture below exercises one
shape the live corpus presented in #3600: a block-style ``lint_suppress:`` with
another code that must survive, a flow-style list that empties, a block whose
items carry justification comments (CP-01-007), a suppression-only entry, and
an item the mapping never names.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

_SCRIPTS = Path(__file__).parents[3] / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        name, _SCRIPTS / f"{name}.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


relabel = _load("relabel_spec_kinds")

_FIXTURE = """\
id: TST
title: Test
description: Test spec file
scope: [production]
groups:
- id: TST-01
  title: Group
  specs:
  - id: TST-01-001
    priority: MUST
    kind: protocol
    statement: TST-01-001 MUST do the thing
    lint_suppress:
    - phantom_path_ref
    - missing_story_reference
  - id: TST-01-002
    priority: MUST
    kind: protocol
    statement: TST-01-002 MUST do the thing
    lint_suppress: [missing_story_reference]
  - id: TST-01-003
    lint_suppress:
    - rationale_too_long
    # No story for the same reason as its parent: internal plumbing the story
    # corpus never asked for.
    - missing_story_reference
    priority: MUST
    kind: protocol
    statement: >-
      TST-01-003 MUST do the thing
      across two lines.
  - id: TST-01-004
    priority: MUST
    kind: project
    statement: TST-01-004 MUST do the thing
    lint_suppress:
    - missing_story_reference
  - id: TST-01-005
    priority: MUST
    kind: protocol
    statement: TST-01-005 MUST stay exactly as it is
    lint_suppress:
    - missing_story_reference
"""

_EXPECTED = """\
id: TST
title: Test
description: Test spec file
scope: [production]
groups:
- id: TST-01
  title: Group
  specs:
  - id: TST-01-001
    priority: MUST
    kind: project
    statement: TST-01-001 MUST do the thing
    lint_suppress:
    - phantom_path_ref
  - id: TST-01-002
    priority: MUST
    kind: process
    statement: TST-01-002 MUST do the thing
  - id: TST-01-003
    lint_suppress:
    - rationale_too_long
    priority: MUST
    kind: project
    statement: >-
      TST-01-003 MUST do the thing
      across two lines.
  - id: TST-01-004
    priority: MUST
    kind: project
    statement: TST-01-004 MUST do the thing
  - id: TST-01-005
    priority: MUST
    kind: protocol
    statement: TST-01-005 MUST stay exactly as it is
    lint_suppress:
    - missing_story_reference
"""


def _run(
    tmp_path: Path, mapping: dict, *flags: str, text: str = _FIXTURE
) -> tuple[int, str]:
    specs_dir = tmp_path / "specs"
    specs_dir.mkdir()
    (specs_dir / "tst.yaml").write_text(text, encoding="utf-8")
    mapping_path = tmp_path / "mapping.json"
    mapping_path.write_text(json.dumps(mapping), encoding="utf-8")
    rc = relabel.main(
        [str(mapping_path), "--specs-dir", str(specs_dir), *flags]
    )
    return rc, (specs_dir / "tst.yaml").read_text(encoding="utf-8")


_MAPPING = {
    "TST-01-001": "project",  # block list keeps its other code
    "TST-01-002": "process",  # flow list empties and disappears
    "TST-01-003": "project",  # justification comments leave with the item
    "TST-01-004": None,  # suppression-only: kind untouched
}


def test_relabel_rewrites_only_the_targeted_lines(tmp_path: Path) -> None:
    rc, text = _run(tmp_path, _MAPPING)
    assert rc == 0
    assert text == _EXPECTED


def test_dry_run_changes_nothing(tmp_path: Path) -> None:
    rc, text = _run(tmp_path, _MAPPING, "--dry-run")
    assert rc == 0
    assert text == _FIXTURE


def test_unknown_spec_id_fails_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc, text = _run(tmp_path, {**_MAPPING, "TST-09-999": "project"})
    assert rc == 1
    assert "TST-09-999" in capsys.readouterr().err
    assert text == _EXPECTED  # the known entries were still applied


def test_relabel_reports_tallies(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(tmp_path, _MAPPING)
    out = capsys.readouterr().out
    assert (
        "3 kind(s) relabeled; 4 missing_story_reference suppression(s) removed"
        in out
    )


# ---------------------------------------------------------------------------
# Shapes the live corpus did not present, which the script must still handle
# without editing anything it was not asked to.
# ---------------------------------------------------------------------------

_HEADER = """\
id: TST
title: Test
description: Test spec file
scope: [production]
groups:
- id: TST-01
  title: Group
  specs:
"""


def test_kind_with_trailing_comment_is_relabeled_and_keeps_the_comment(
    tmp_path: Path,
) -> None:
    text = _HEADER + (
        "  - id: TST-01-001\n"
        "    priority: MUST\n"
        "    kind: protocol  # decided in #1234\n"
        "    statement: TST-01-001 MUST do the thing\n"
    )
    rc, out = _run(tmp_path, {"TST-01-001": "project"}, text=text)
    assert rc == 0
    assert "    kind: project  # decided in #1234\n" in out


def test_quoted_and_commented_list_entries_are_parsed(tmp_path: Path) -> None:
    text = _HEADER + (
        "  - id: TST-01-001\n"
        "    priority: MUST\n"
        "    kind: protocol\n"
        "    statement: TST-01-001 MUST do the thing\n"
        "    lint_suppress:\n"
        '    - "phantom_path_ref"  # the path is illustrative\n'
        "    - missing_story_reference  # no story yet\n"
    )
    rc, out = _run(tmp_path, {"TST-01-001": "project"}, text=text)
    assert rc == 0
    assert out.endswith(
        "    lint_suppress:\n"
        '    - "phantom_path_ref"  # the path is illustrative\n'
    )
    assert "missing_story_reference" not in out


@pytest.mark.parametrize(
    ("flow", "expected"),
    [
        ("['missing_story_reference']", None),
        ('["missing_story_reference"]', None),
        ("[missing_story_reference]  # no story yet", None),
        (
            "['phantom_path_ref', 'missing_story_reference']  # path is a sketch",
            "    lint_suppress: ['phantom_path_ref']  # path is a sketch\n",
        ),
    ],
)
def test_quoted_and_commented_flow_entries_are_stripped(
    tmp_path: Path, flow: str, expected: str | None
) -> None:
    text = _HEADER + (
        "  - id: TST-01-001\n"
        "    priority: MUST\n"
        "    kind: protocol\n"
        "    statement: TST-01-001 MUST do the thing\n"
        f"    lint_suppress: {flow}\n"
    )
    rc, out = _run(tmp_path, {"TST-01-001": "project"}, text=text)
    assert rc == 0
    assert "missing_story_reference" not in out
    if expected is None:
        assert "lint_suppress" not in out
    else:
        assert out.endswith(expected)


def test_null_lint_suppress_header_is_left_alone(tmp_path: Path) -> None:
    text = _HEADER + (
        "  - id: TST-01-001\n"
        "    priority: MUST\n"
        "    kind: protocol\n"
        "    lint_suppress:\n"
        "    statement: TST-01-001 MUST do the thing\n"
    )
    rc, out = _run(tmp_path, {"TST-01-001": "project"}, text=text)
    assert rc == 0
    assert out == text.replace("kind: protocol", "kind: project")


def test_unparseable_list_entry_fails_the_run_instead_of_orphaning_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = _HEADER + (
        "  - id: TST-01-001\n"
        "    priority: MUST\n"
        "    kind: protocol\n"
        "    statement: TST-01-001 MUST do the thing\n"
        "    lint_suppress:\n"
        "    - {code: missing_story_reference}\n"
    )
    rc, out = _run(tmp_path, {"TST-01-001": "project"}, text=text)
    assert rc == 2
    assert "unparseable lint_suppress entry" in capsys.readouterr().err
    assert out == text


def test_missing_kind_line_is_reported_and_fails_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = _HEADER + (
        "  - id: TST-01-001\n"
        "    priority: MUST\n"
        "    statement: TST-01-001 MUST do the thing\n"
        "    lint_suppress: [missing_story_reference]\n"
    )
    rc, out = _run(tmp_path, {"TST-01-001": "project"}, text=text)
    assert rc == 1
    assert "TST-01-001" in capsys.readouterr().err
    assert "lint_suppress" not in out  # the suppression was still stripped


def test_specs_dir_without_a_value_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mapping_path = tmp_path / "mapping.json"
    mapping_path.write_text("{}", encoding="utf-8")
    rc = relabel.main([str(mapping_path), "--specs-dir"])
    assert rc == 2
    assert "--specs-dir" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# The object form: a relabel *to* protocol, where the suppression comes back
# with the kind instead of leaving with it, or a story replaces it (#4312).
# ---------------------------------------------------------------------------

_PROJECT_ITEMS = _HEADER + (
    "  - id: TST-01-001\n"
    "    priority: MUST\n"
    "    kind: project\n"
    "    statement: TST-01-001 MUST do the thing\n"
    "    lint_suppress:\n"
    "    - testable_without_steps\n"
    "  - id: TST-01-002\n"
    "    priority: MUST\n"
    "    kind: project\n"
    "    statement: TST-01-002 MUST do the thing\n"
    "\n"
    "  - id: TST-01-003\n"
    "    priority: MUST_NOT\n"
    "    kind: project\n"
    "    statement: TST-01-003 MUST NOT do the thing\n"
)


def test_revert_to_protocol_adds_suppression_or_stories(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each item gets exactly the one field its instruction names."""
    rc, out = _run(
        tmp_path,
        {
            "TST-01-001": {"kind": "protocol", "suppress": True},
            "TST-01-002": {
                "kind": "protocol",
                "stories": ["story_2022_045", "story_2022_088"],
            },
            "TST-01-003": {"kind": "protocol"},
        },
        text=_PROJECT_ITEMS,
    )
    assert rc == 0
    assert out == _HEADER + (
        "  - id: TST-01-001\n"
        "    priority: MUST\n"
        "    kind: protocol\n"
        "    statement: TST-01-001 MUST do the thing\n"
        "    lint_suppress:\n"
        "    - testable_without_steps\n"
        "    - missing_story_reference\n"
        "  - id: TST-01-002\n"
        "    priority: MUST\n"
        "    kind: protocol\n"
        "    statement: TST-01-002 MUST do the thing\n"
        "    stories:\n"
        "    - story_2022_045\n"
        "    - story_2022_088\n"
        "\n"
        "  - id: TST-01-003\n"
        "    priority: MUST_NOT\n"
        "    kind: protocol\n"
        "    statement: TST-01-003 MUST NOT do the thing\n"
    )
    assert (
        "1 missing_story_reference suppression(s) added; "
        "1 stories: list(s) added" in capsys.readouterr().out
    )


def test_stories_strip_an_existing_suppression(tmp_path: Path) -> None:
    """A story is what SR-11-003 asks for, so the suppression leaves with it."""
    text = _HEADER + (
        "  - id: TST-01-001\n"
        "    priority: MUST\n"
        "    kind: project\n"
        "    statement: TST-01-001 MUST do the thing\n"
        "    lint_suppress: [missing_story_reference]\n"
    )
    rc, out = _run(
        tmp_path,
        {"TST-01-001": {"kind": "protocol", "stories": ["story_2022_045"]}},
        text=text,
    )
    assert rc == 0
    assert "lint_suppress" not in out
    assert out.endswith("    stories:\n    - story_2022_045\n")


def test_suppressing_an_already_suppressed_item_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = _HEADER + (
        "  - id: TST-01-001\n"
        "    priority: MUST\n"
        "    kind: project\n"
        "    statement: TST-01-001 MUST do the thing\n"
        "    lint_suppress: [missing_story_reference]\n"
    )
    rc, out = _run(
        tmp_path,
        {"TST-01-001": {"kind": "protocol", "suppress": True}},
        text=text,
    )
    assert rc == 0
    assert out.count("missing_story_reference") == 1
    assert "already carried missing_story_reference (1)" in (
        capsys.readouterr().out
    )


_STORIED = _HEADER + (
    "  - id: TST-01-001\n"
    "    priority: MUST\n"
    "    kind: project\n"
    "    statement: TST-01-001 MUST do the thing\n"
    "    stories:\n"
    "    - story_2022_001\n"
)


def test_stories_on_an_item_that_has_them_fails_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc, out = _run(
        tmp_path,
        {"TST-01-001": {"kind": "protocol", "stories": ["story_2022_045"]}},
        text=_STORIED,
    )
    assert rc == 2
    assert "already has a stories: field" in capsys.readouterr().err
    assert out == _STORIED


def test_a_failing_item_leaves_every_file_unwritten(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Files are all computed before any is written, so no run half-applies.

    ``a.yaml`` sorts first and would be rewritten; ``b.yaml``'s item already
    has ``stories:`` and fails, so ``a.yaml`` must come back byte for byte.
    """
    specs_dir = tmp_path / "specs"
    specs_dir.mkdir()
    first = _FIXTURE
    second = _STORIED.replace("TST-01-001", "TST-02-001")
    (specs_dir / "a.yaml").write_text(first, encoding="utf-8")
    (specs_dir / "b.yaml").write_text(second, encoding="utf-8")
    mapping_path = tmp_path / "mapping.json"
    mapping_path.write_text(
        json.dumps(
            {
                "TST-01-001": "project",
                "TST-02-001": {
                    "kind": "protocol",
                    "stories": ["story_2022_045"],
                },
            }
        ),
        encoding="utf-8",
    )
    rc = relabel.main([str(mapping_path), "--specs-dir", str(specs_dir)])
    assert rc == 2
    assert "no file changed" in capsys.readouterr().err
    assert (specs_dir / "a.yaml").read_text(encoding="utf-8") == first
    assert (specs_dir / "b.yaml").read_text(encoding="utf-8") == second


@pytest.mark.parametrize("raw", [["TST-01-001"], "TST-01-001", 3])
def test_a_mapping_that_is_not_an_object_is_a_usage_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    raw: int | list[str] | str,
) -> None:
    specs_dir = tmp_path / "specs"
    specs_dir.mkdir()
    (specs_dir / "tst.yaml").write_text(_FIXTURE, encoding="utf-8")
    mapping_path = tmp_path / "mapping.json"
    mapping_path.write_text(json.dumps(raw), encoding="utf-8")
    rc = relabel.main([str(mapping_path), "--specs-dir", str(specs_dir)])
    assert rc == 2
    assert "expected a JSON object" in capsys.readouterr().err
    assert (specs_dir / "tst.yaml").read_text(encoding="utf-8") == _FIXTURE


@pytest.mark.parametrize(
    "value",
    [
        {"kind": "protocol", "stories": ["story_2022_045"], "suppress": True},
        {"kind": "protocol", "story": ["story_2022_045"]},
        {"kind": 3},
        {"kind": "protocol", "stories": "story_2022_045"},
        {"kind": "protocol", "stories": [""]},
        {"kind": "protocol", "stories": ["story_2022_045"] * 2},
        {"kind": "protocol", "suppress": "yes"},
        ["protocol"],
    ],
)
def test_malformed_instruction_is_a_usage_error_and_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], value: object
) -> None:
    rc, out = _run(tmp_path, {"TST-01-001": value}, text=_PROJECT_ITEMS)
    assert rc == 2
    assert "invalid mapping: TST-01-001" in capsys.readouterr().err
    assert out == _PROJECT_ITEMS
