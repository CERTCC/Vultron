"""Tests for vultron.metadata.specs.rationale (MS-10-013, MS-10-015).

This module covers the two advisory worklists, the per-file filter, and the
``spec-rationale`` command line. The schema test that a requirement with no
rationale fails to load (MS-10-012) is in ``test_schema.py``.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from vultron.metadata.specs.rationale import (
    adr_link_candidates,
    history_labels,
    history_narration_hits,
    live_adr_bodies,
    load_with_files,
    main,
    report_lines,
)
from vultron.metadata.specs.schema import cited_spec_ids


def _spec(
    spec_id: str, rationale: str = "It prevents a gap.", **extra: Any
) -> dict[str, Any]:
    return {
        "id": spec_id,
        "priority": "SHOULD",
        "kind": "project",
        "statement": f"{spec_id} SHOULD do the thing",
        "rationale": rationale,
        **extra,
    }


def _write_file(spec_dir: Path, prefix: str, *specs: dict) -> None:
    data = {
        "id": prefix,
        "title": f"{prefix} file",
        "description": f"{prefix} test specs",
        "scope": ["production"],
        "groups": [
            {"id": f"{prefix}-01", "title": "Group", "specs": list(specs)}
        ],
    }
    (spec_dir / f"{prefix.lower()}.yaml").write_text(yaml.dump(data))


def _write_adr(adr_dir: Path, name: str, status: str, body: str) -> None:
    (adr_dir / name).write_text(
        "---\n"
        f"status: {status}\n"
        "created: 2026-01-01\n"
        "updated: 2026-01-01\n"
        "revision: 1\n"
        "---\n\n"
        f"# {name}\n\n{body}\n"
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Two spec files and three records: live, rejected and archived."""
    spec_dir = tmp_path / "specs"
    spec_dir.mkdir()
    _write_file(
        spec_dir,
        "AAA",
        _spec("AAA-01-001"),
        _spec("AAA-01-002"),
        _spec("AAA-01-003", rationale="Added in #123 after review."),
        _spec("AAA-01-004", adr=["ADR-0001"]),
    )
    _write_file(
        spec_dir,
        "BBB",
        _spec("BBB-01-001"),
        _spec("BBB-01-002", rationale="It was previously optional."),
    )
    adr_dir = tmp_path / "docs" / "adr"
    (adr_dir / "archived").mkdir(parents=True)
    _write_adr(
        adr_dir,
        "0001-live.md",
        "accepted",
        "Generates AAA-01-001, AAA-01-004 and BBB-01-001; ZZZ-01-001 is gone.",
    )
    _write_adr(adr_dir, "0002-rejected.md", "rejected", "Names AAA-01-002.")
    _write_adr(
        adr_dir / "archived", "0003-old.md", "accepted", "Names AAA-01-003."
    )
    return tmp_path


def test_load_with_files_names_each_requirement_file(repo: Path) -> None:
    registry, owner = load_with_files(repo / "specs")
    assert owner["AAA-01-004"] == "specs/aaa.yaml"
    assert owner["BBB-01-002"] == "specs/bbb.yaml"
    assert owner.keys() == registry.all_specs.keys()


# --- history-narration worklist (MS-10-015) ---------------------------------


@pytest.mark.spec("MS-10-015")
@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("Fixed in #4170.", "issue reference"),
        ("A PR reverted it.", "pull request"),
        ("See CONCERN-2382.", "planning item"),
        ("This was previously a SHOULD.", "prior state"),
        ("It no longer applies to joins.", "prior state"),
        ("The field was renamed last year.", "edit event"),
        ("Upgraded from SHOULD to MUST.", "edit event"),
        ("Holds until ADR-0099 lands.", "until a decision"),
        ("Until ADR-0099 lands, it holds.", "until a decision"),
        ("Rejected in PR #4170.", "pull request"),
        ("Agents used to skip the check.", "prior state"),
    ],
)
def test_history_labels_flag_narration(text: str, label: str) -> None:
    assert label in history_labels(text)


@pytest.mark.spec("MS-10-015")
@pytest.mark.parametrize(
    "text",
    [
        "Without it, a receiver cannot tell a duplicate from a new message.",
        "A count pinned to the live value races every concurrent change.",
        "Prevents a replica from diverging from the canonical ledger.",
        "A PR-only growth guard has no shared number to race.",
        "Each PR must say what it closes, so reviewers can map the diff.",
        "The marker is used to find the owner of each requirement.",
        "The marker is only used to find the owner.",
        "The marker is also used to find the owner.",
        "It's used to find the owner.",
        "The marker isn't used to find the owner.",
        "The marker is commonly used to find the owner.",
        "The marker is\n    used to find the owner.",
    ],
)
def test_history_labels_pass_a_reason(text: str) -> None:
    assert history_labels(text) == ()


@pytest.mark.spec("MS-10-015")
def test_history_hits_name_each_flagged_requirement_and_file(
    repo: Path,
) -> None:
    hits = history_narration_hits(*load_with_files(repo / "specs"))
    assert [(h.spec_id, h.spec_file, h.labels) for h in hits] == [
        ("AAA-01-003", "specs/aaa.yaml", ("issue reference",)),
        ("BBB-01-002", "specs/bbb.yaml", ("prior state",)),
    ]


# --- candidate ADR links (MS-10-015) ----------------------------------------


@pytest.mark.spec("MS-10-015")
def test_live_adr_bodies_skip_retired_and_archived_records(repo: Path) -> None:
    bodies = live_adr_bodies(repo)
    assert set(bodies) == {"ADR-0001"}
    assert "AAA-01-001" in bodies["ADR-0001"]


@pytest.mark.spec("MS-10-015")
def test_adr_link_candidates_omit_cited_and_unknown_ids(repo: Path) -> None:
    """A cited record and an ID naming no requirement are not candidates."""
    candidates = adr_link_candidates(
        *load_with_files(repo / "specs"), live_adr_bodies(repo)
    )
    assert [(c.spec_id, c.spec_file, c.adr_id) for c in candidates] == [
        ("AAA-01-001", "specs/aaa.yaml", "ADR-0001"),
        ("BBB-01-001", "specs/bbb.yaml", "ADR-0001"),
    ]


@pytest.fixture
def ranged_specs(tmp_path: Path) -> Path:
    """CCC-01 with a gap at 003, CCC-02, and DDD-01 with a sub-item 002b.

    Nothing cites a record.
    """
    data = {
        "id": "CCC",
        "title": "CCC file",
        "description": "CCC test specs",
        "scope": ["production"],
        "groups": [
            {
                "id": "CCC-01",
                "title": "One",
                "specs": [_spec(f"CCC-01-00{n}") for n in (1, 2, 4, 5)],
            },
            {
                "id": "CCC-02",
                "title": "Two",
                "specs": [_spec(f"CCC-02-00{n}") for n in (1, 2)],
            },
        ],
    }
    (tmp_path / "ccc.yaml").write_text(yaml.dump(data))
    _write_file(
        tmp_path,
        "DDD",
        *(_spec(f"DDD-01-00{n}") for n in ("1", "2", "2b", "3")),
    )
    return tmp_path


def _named_ids(spec_dir: Path, body: str) -> list[str]:
    return [
        c.spec_id
        for c in adr_link_candidates(
            *load_with_files(spec_dir), {"ADR-0001": body}
        )
    ]


@pytest.mark.spec("MS-10-015")
@pytest.mark.parametrize(
    "body",
    [
        "Covers CCC-01-001 through CCC-01-004.",
        "Covers CCC-01-001 thru CCC-01-004.",
        "Covers CCC-01-001 to CCC-01-004.",
        "Covers CCC-01-001–004.",
        "Covers CCC-01-001–CCC-01-004.",
        "Covers CCC-01-001 — 01-004.",
        "Covers CCC-01-001..004.",
        "Covers CCC-01-001 through\n  CCC-01-004.",
    ],
)
def test_adr_link_candidates_expand_id_ranges(
    ranged_specs: Path, body: str
) -> None:
    """A range names every real ID between its ends; the gap yields nothing."""
    assert _named_ids(ranged_specs, body) == [
        "CCC-01-001",
        "CCC-01-002",
        "CCC-01-004",
    ]


@pytest.mark.spec("MS-10-015")
@pytest.mark.parametrize(
    "body", ["CCC-01-004 through CCC-02-001.", "CCC-01-004–02-001."]
)
def test_adr_link_candidates_expand_cross_group_ranges(
    ranged_specs: Path, body: str
) -> None:
    assert _named_ids(ranged_specs, body) == [
        "CCC-01-004",
        "CCC-01-005",
        "CCC-02-001",
    ]


@pytest.mark.spec("MS-10-015")
def test_adr_link_candidates_expand_slash_lists(ranged_specs: Path) -> None:
    assert _named_ids(ranged_specs, "See DDD-01-001/003 and CCC-02-002.") == [
        "CCC-02-002",
        "DDD-01-001",
        "DDD-01-003",
    ]


@pytest.mark.spec("MS-10-015")
@pytest.mark.parametrize(
    "body", ["CCC-01-001 through DDD-01-003.", "CCC-01-001–DDD-01-003."]
)
def test_adr_link_candidates_keep_only_ends_of_a_mixed_prefix_range(
    ranged_specs: Path, body: str
) -> None:
    assert _named_ids(ranged_specs, body) == [
        "CCC-01-001",
        "DDD-01-003",
    ]


@pytest.mark.spec("MS-10-015")
@pytest.mark.parametrize(
    "body", ["CCC-01-001 to 005 more.", "CCC-01-001 through 01-005."]
)
def test_adr_link_candidates_do_not_read_a_word_and_number_as_a_range(
    ranged_specs: Path, body: str
) -> None:
    """After a range word only a full ID ends a range; a bare number is prose."""
    assert _named_ids(ranged_specs, body) == ["CCC-01-001"]


@pytest.mark.spec("MS-10-015")
def test_adr_link_candidates_ignore_a_backward_range(
    ranged_specs: Path,
) -> None:
    assert _named_ids(ranged_specs, "CCC-01-005–002.") == ["CCC-01-005"]


@pytest.mark.spec("MS-10-015")
def test_adr_link_candidates_do_not_read_a_plain_hyphen_as_a_range(
    ranged_specs: Path,
) -> None:
    assert _named_ids(ranged_specs, "CCC-01-001-004.") == ["CCC-01-001"]


@pytest.mark.spec("MS-10-015")
@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Covers DDD-01-002b.", ["DDD-01-002b"]),
        (
            "DDD-01-001 through DDD-01-002.",
            ["DDD-01-001", "DDD-01-002", "DDD-01-002b"],
        ),
        ("DDD-01-001–002b.", ["DDD-01-001", "DDD-01-002", "DDD-01-002b"]),
        ("DDD-01-001/002b.", ["DDD-01-001", "DDD-01-002b"]),
    ],
)
def test_adr_link_candidates_name_sub_item_ids(
    ranged_specs: Path, body: str, expected: list[str]
) -> None:
    """A sub-item letter is part of the ID, literal or inside a range or list."""
    assert _named_ids(ranged_specs, body) == expected


@pytest.mark.spec("MS-10-015")
def test_cited_spec_ids_keep_an_unknown_literal_and_expand_only_known_ids() -> (
    None
):
    assert cited_spec_ids(
        "ZZZ-01-001, and CCC-01-001 to CCC-01-009.",
        ["CCC-01-001", "CCC-01-002", "CCC-02-001"],
    ) == {"ZZZ-01-001", "CCC-01-001", "CCC-01-002", "CCC-01-009"}


def test_cited_spec_ids_keep_a_written_short_end_and_skip_spaced_prose() -> (
    None
):
    known = ["CCC-01-001", "CCC-01-002", "CCC-01-050"]

    assert cited_spec_ids("CCC-01-001–009.", known) == {
        "CCC-01-001",
        "CCC-01-002",
        "CCC-01-009",
    }
    assert cited_spec_ids("CCC-01-001 — 100 actors.", known) == {"CCC-01-001"}


# --- per-file reports and the command line ----------------------------------


@pytest.mark.spec("MS-10-015")
@pytest.mark.parametrize(
    ("report", "expected"),
    [
        (
            "history",
            [
                "specs/bbb.yaml: BBB-01-002: rationale may narrate history "
                "(prior state)"
            ],
        ),
        (
            "adr-links",
            [
                "specs/bbb.yaml: BBB-01-001: ADR-0001 names it, but its adr: "
                "does not cite ADR-0001"
            ],
        ),
    ],
)
def test_report_lines_filter_by_spec_file(
    repo: Path, report: str, expected: list[str]
) -> None:
    assert report_lines(report, repo, ["specs/bbb.yaml"]) == expected


def test_report_lines_without_filter_keep_every_file(repo: Path) -> None:
    assert report_lines("history", repo) == [
        "specs/aaa.yaml: AAA-01-003: rationale may narrate history "
        "(issue reference)",
        "specs/bbb.yaml: BBB-01-002: rationale may narrate history "
        "(prior state)",
    ]


def test_report_lines_refuse_an_unknown_spec_file(repo: Path) -> None:
    with pytest.raises(ValueError, match="not a spec file"):
        report_lines("history", repo, ["specs/nope.yaml"])


def test_report_lines_refuse_an_unknown_report(repo: Path) -> None:
    with pytest.raises(ValueError, match="unknown report"):
        report_lines("everything", repo)


def test_cli_prints_the_report_and_exits_zero(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (repo / "pyproject.toml").write_text("")
    monkeypatch.chdir(repo)
    main(["history", "--file", "aaa.yaml"])
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "specs/aaa.yaml: AAA-01-003: rationale may narrate history "
        "(issue reference)",
        "[INFO] 1 item(s) in the history report",
    ]


@pytest.mark.parametrize("name", ["specs/bbb.yaml", "bbb.yaml"])
def test_cli_file_narrows_to_one_spec_file(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    (repo / "pyproject.toml").write_text("")
    monkeypatch.chdir(repo)
    main(["history", "--file", name])
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == "[INFO] 1 item(s) in the history report"
    assert any("BBB-01-002" in line for line in lines)
    assert not any("AAA-01-003" in line for line in lines)


def test_cli_rejects_an_unknown_spec_file(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (repo / "pyproject.toml").write_text("")
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as exc:
        main(["history", "--file", "nope.yaml"])
    assert exc.value.code == 2
    assert "not a spec file" in capsys.readouterr().err
