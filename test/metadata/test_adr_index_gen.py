"""Tests for vultron.metadata.adr.index_gen (MS-14-003, MS-14-006, ADR-0043)."""

from pathlib import Path
from typing import Any

import pytest

from test.metadata._adr_stubs import write_adr_stub
from vultron.metadata.adr.index_gen import (
    duplicate_numbers,
    generate_index,
    main,
    nav_placement_faults,
)


def _write_adr(
    adr_dir: Path, num: str, status: str, title: str, **links: Any
) -> None:
    write_adr_stub(adr_dir, f"{num}-stub.md", status, title, **links)


def _scaffold(tmp_path: Path) -> Path:
    """Create a minimal repo with pyproject.toml + docs/adr/ + mkdocs.yml."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    adr_dir = tmp_path / "docs" / "adr"
    adr_dir.mkdir(parents=True)
    (adr_dir / "index.md").write_text(
        "# Decisions\n\nPreamble prose.\n\n## Accepted ADRs\n\n- old\n"
    )
    return adr_dir


class TestGenerateIndex:
    def test_sections_by_status(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        _write_adr(adr_dir, "0002", "proposed", "Second")
        _write_adr(adr_dir, "0003", "rejected", "Third")
        _write_adr(
            adr_dir,
            "0004",
            "superseded",
            "Fourth",
            superseded_by="0001-stub.md",
        )

        out = generate_index(tmp_path)

        assert "Preamble prose." in out  # preamble preserved
        assert "## Accepted ADRs" in out
        # ADR-0001 under Accepted, ADR-0002 under Proposed, etc.
        accepted = out.split("## Accepted ADRs")[1].split("## Proposed")[0]
        assert "ADR-0001 First" in accepted
        assert "ADR-0002" not in accepted
        proposed = out.split("## Proposed ADRs")[1].split("## Rejected")[0]
        assert "ADR-0002 Second" in proposed
        retired = out.split("## Superseded / Archived ADRs")[1]
        assert "ADR-0004 Fourth" in retired
        assert "superseded by 0001-stub.md" in retired

    def test_accepted_provisional_annotated(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted-provisional", "Shaky")
        out = generate_index(tmp_path)
        assert "[ADR-0001 Shaky](0001-stub.md) *(provisional)*" in out

    def test_partially_superseded_is_annotated_but_stays_accepted(
        self, tmp_path: Path
    ) -> None:
        """ADR-0012's case: one decision replaced, the rest still in force.

        Retiring the whole ADR would discard the decisions that still hold, so
        the status stays ``accepted``. But an unannotated accepted entry reads as
        wholly current, and the index is where a reader chooses what to open —
        which is how ADR-0012 kept being cited for a DataLayer layout ADR-0073
        had replaced.
        """
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "Replacement")
        _write_adr(
            adr_dir,
            "0002",
            "accepted",
            "Older",
            partially_superseded_by="0001-stub.md",
        )

        out = generate_index(tmp_path)

        accepted = out.split("## Accepted ADRs")[1].split("## Proposed")[0]
        assert (
            "[ADR-0002 Older](0002-stub.md) — partially superseded by"
            " 0001-stub.md" in accepted
        )
        # Not retired: it is not in the archived section and keeps its status.
        assert "ADR-0002" not in out.split("## Superseded / Archived ADRs")[1]

    @pytest.mark.spec("MS-14-011")
    def test_successor_line_names_what_it_supersedes(
        self, tmp_path: Path
    ) -> None:
        """The successor side is shown, so a reader of either ADR sees the link."""
        adr_dir = _scaffold(tmp_path)
        _write_adr(
            adr_dir,
            "0003",
            "accepted",
            "New",
            supersedes=["0001-stub.md", "0002-stub.md"],
            partially_supersedes=["0004-stub.md", "0005-stub.md"],
        )

        out = generate_index(tmp_path)

        accepted = out.split("## Accepted ADRs")[1].split("## Proposed")[0]
        assert (
            "[ADR-0003 New](0003-stub.md) — supersedes 0001-stub.md,"
            " 0002-stub.md; partially supersedes 0004-stub.md, 0005-stub.md"
            in accepted
        )

    @pytest.mark.spec("MS-14-011")
    def test_partial_successor_line(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(
            adr_dir,
            "0002",
            "proposed",
            "New",
            partially_supersedes="0001-stub.md",
        )
        out = generate_index(tmp_path)
        proposed = out.split("## Proposed ADRs")[1].split("## Rejected")[0]
        assert (
            "[ADR-0002 New](0002-stub.md) — partially supersedes 0001-stub.md"
            in proposed
        )

    @pytest.mark.spec("MS-14-011")
    @pytest.mark.spec("MS-14-027")
    def test_list_valued_forward_pointers_are_joined(
        self, tmp_path: Path
    ) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(
            adr_dir,
            "0001",
            "accepted",
            "Old",
            partially_superseded_by=["0002-stub.md", "ADR-0003"],
        )
        _write_adr(
            adr_dir,
            "0004",
            "superseded",
            "Older",
            superseded_by=["0002-stub.md", "0003-stub.md"],
        )

        out = generate_index(tmp_path)

        accepted = out.split("## Accepted ADRs")[1].split("## Proposed")[0]
        assert (
            "[ADR-0001 Old](0001-stub.md) — partially superseded by"
            " 0002-stub.md, ADR-0003" in accepted
        )
        retired = out.split("## Superseded / Archived ADRs")[1]
        assert (
            "[ADR-0004 Older](0004-stub.md) — superseded by 0002-stub.md,"
            " 0003-stub.md" in retired
        )

    @pytest.mark.spec("MS-14-011")
    def test_retired_successor_shows_both_sides(self, tmp_path: Path) -> None:
        """An ADR that was itself retired still names what it retired."""
        adr_dir = _scaffold(tmp_path)
        _write_adr(
            adr_dir,
            "0002",
            "superseded",
            "Middle",
            superseded_by="0003-stub.md",
            supersedes="0001-stub.md",
        )
        out = generate_index(tmp_path)
        retired = out.split("## Superseded / Archived ADRs")[1]
        assert (
            "[ADR-0002 Middle](0002-stub.md) — superseded by 0003-stub.md;"
            " supersedes 0001-stub.md" in retired
        )

    def test_unlinked_adr_has_no_annotation(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "Plain")
        out = generate_index(tmp_path)
        assert "- [ADR-0001 Plain](0001-stub.md)\n" in out

    def test_numeric_ordering(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0010", "accepted", "Ten")
        _write_adr(adr_dir, "0002", "accepted", "Two")
        out = generate_index(tmp_path)
        assert out.index("ADR-0002") < out.index("ADR-0010")

    def test_redundant_adr_prefix_stripped(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "ADR-0001: Real Title")
        out = generate_index(tmp_path)
        assert "ADR-0001 Real Title" in out
        assert "ADR-0001 ADR-0001" not in out

    def test_generate_is_idempotent(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        first = generate_index(tmp_path)
        (adr_dir / "index.md").write_text(first)
        assert generate_index(tmp_path) == first


_UNNAVVED = "not_in_nav: |\n  adr/*.md\n  adr/archived/*.md\n"


@pytest.mark.spec("MS-14-006")
@pytest.mark.spec("MS-14-017")
@pytest.mark.spec("MS-14-018")
@pytest.mark.spec("DF-11-003")
class TestNavPlacementFaults:
    """ADRs are working record: out of the nav, matched by ``not_in_nav``."""

    def test_unnavved_and_matched_is_clean(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        (tmp_path / "mkdocs.yml").write_text(
            "nav:\n  - Home: 'index.md'\n" + _UNNAVVED
        )
        assert nav_placement_faults(tmp_path) == []

    def test_adr_in_nav_is_reported(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        _write_adr(adr_dir, "0002", "accepted", "Second")
        (tmp_path / "mkdocs.yml").write_text(
            "nav:\n  - x: 'adr/0001-stub.md'\n" + _UNNAVVED
        )
        faults = nav_placement_faults(tmp_path)
        assert len(faults) == 1
        assert faults[0].startswith("docs/adr/0001-stub.md is listed")
        assert "MS-14-017" in faults[0]

    def test_adr_matched_by_no_pattern_is_reported(
        self, tmp_path: Path
    ) -> None:
        """Absent from the nav is not enough: the build warns on the omission."""
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        (tmp_path / "mkdocs.yml").write_text(
            "nav:\n  - Home: 'index.md'\nnot_in_nav: |\n  adr/archived/*.md\n"
        )
        faults = nav_placement_faults(tmp_path)
        assert len(faults) == 1
        assert "not matched by not_in_nav" in faults[0]

    def test_archived_adrs_are_checked_too(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        archived = adr_dir / "archived"
        archived.mkdir()
        _write_adr(
            archived, "0001", "superseded", "Old", superseded_by="0002-x.md"
        )
        _write_adr(adr_dir, "0002", "accepted", "New")
        (tmp_path / "mkdocs.yml").write_text(
            "nav:\n  - x: 'adr/archived/0001-stub.md'\n" + _UNNAVVED
        )
        faults = nav_placement_faults(tmp_path)
        assert len(faults) == 1
        assert faults[0].startswith("docs/adr/archived/0001-stub.md is listed")

    def test_path_in_a_comment_is_not_a_nav_entry(
        self, tmp_path: Path
    ) -> None:
        """The nav is walked structurally, not substring-matched."""
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        (tmp_path / "mkdocs.yml").write_text(
            "nav:\n"
            "  - Home: 'index.md'\n"
            "# see also adr/0001-stub.md for context\n" + _UNNAVVED
        )
        assert nav_placement_faults(tmp_path) == []

    def test_tolerates_mkdocs_custom_tags(self, tmp_path: Path) -> None:
        """`!ENV` / `!!python/name:` tags must not crash the nav parse."""
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        (tmp_path / "mkdocs.yml").write_text(
            "plugins:\n"
            "  - search\n"
            "  - mkdocstrings:\n"
            "      enabled: !ENV [ENABLE_MKDOCSTRINGS, true]\n"
            "markdown_extensions:\n"
            "  - pymdownx.emoji:\n"
            "      emoji_generator: !!python/name:material.extensions"
            ".emoji.to_svg\n"
            "nav:\n"
            "  - Home: 'index.md'\n" + _UNNAVVED
        )
        assert nav_placement_faults(tmp_path) == []

    def test_committed_tree_has_no_faults(self) -> None:
        assert nav_placement_faults() == []


class TestMainCLI:
    def _scaffold_synced(self, tmp_path: Path) -> Path:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        (tmp_path / "mkdocs.yml").write_text(
            "nav:\n  - Home: 'index.md'\n" + _UNNAVVED
        )
        return adr_dir

    def test_write_makes_index_current(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        adr_dir = self._scaffold_synced(tmp_path)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("sys.argv", ["adr-index", "--write"])
        main()
        # index.md now equals generate_index → --check passes
        assert generate_index(tmp_path) == (adr_dir / "index.md").read_text(
            encoding="utf-8"
        )

    def test_check_passes_when_in_sync(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._scaffold_synced(tmp_path)
        monkeypatch.chdir(tmp_path)
        # sync the index first
        monkeypatch.setattr("sys.argv", ["adr-index", "--write"])
        main()
        monkeypatch.setattr("sys.argv", ["adr-index", "--check"])
        main()  # exit 0 → no SystemExit

    def test_check_exits_1_when_stale(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._scaffold_synced(tmp_path)
        monkeypatch.chdir(tmp_path)
        # index.md is the stub scaffold, not the generated content → stale
        monkeypatch.setattr("sys.argv", ["adr-index", "--check"])
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 1

    def test_check_exits_1_when_an_adr_is_navved(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        # sync index but put the ADR in the nav
        (tmp_path / "mkdocs.yml").write_text(
            "nav:\n  - First: 'adr/0001-stub.md'\n" + _UNNAVVED
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("sys.argv", ["adr-index", "--write"])
        main()
        monkeypatch.setattr("sys.argv", ["adr-index", "--check"])
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 1


def _write_adr_named(
    adr_dir: Path, filename: str, status: str, title: str
) -> None:
    """Write an ADR at an explicit filename, so two can share a number."""
    (adr_dir / filename).write_text(
        f"---\nstatus: {status}\ncreated: 2020-01-01\nupdated: 2020-01-01\n"
        f"revision: 1\n---\n# {title}\n"
    )


class TestDuplicateNumbers:
    """Two ADRs must not share a number (#1872's branch hit this four times)."""

    def test_no_duplicates_returns_empty(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "First")
        _write_adr(adr_dir, "0002", "accepted", "Second")

        assert duplicate_numbers(tmp_path) == {}

    def test_two_files_claiming_one_number_are_reported(
        self, tmp_path: Path
    ) -> None:
        """The exact collision an unlanded ADR hits when main allocates first.

        An ADR number is `max(existing) + 1` at authoring time and is not
        *reserved* until the PR merges, so a long-lived branch's claim is
        invalidated by any ADR that lands ahead of it.
        """
        adr_dir = _scaffold(tmp_path)
        _write_adr_named(
            adr_dir, "0070-outbox-terminal-state.md", "accepted", "Theirs"
        )
        _write_adr_named(
            adr_dir, "0070-per-actor-storage.md", "accepted", "Ours"
        )

        dupes = duplicate_numbers(tmp_path)
        assert set(dupes) == {"0070"}
        assert sorted(dupes["0070"]) == [
            "0070-outbox-terminal-state.md",
            "0070-per-actor-storage.md",
        ]

    def test_check_fails_and_names_both_claimants(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """``--check`` must fail: rendering both entries silently is the bug."""
        adr_dir = _scaffold(tmp_path)
        _write_adr_named(adr_dir, "0070-a.md", "accepted", "A")
        _write_adr_named(adr_dir, "0070-b.md", "accepted", "B")
        (tmp_path / "mkdocs.yml").write_text(
            "nav:\n  - A: 'adr/0070-a.md'\n  - B: 'adr/0070-b.md'\n"
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("sys.argv", ["adr-index", "--check"])

        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "ADR-0070 is claimed by 2 files" in err
        assert "0070-a.md" in err
        assert "0070-b.md" in err

    def test_write_refuses_rather_than_rendering_a_duplicate(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """``--write`` must not produce an index with two ADR-0070 lines.

        Regenerating happily rendered both, which is how four successive
        collisions went unnoticed until merge time.
        """
        adr_dir = _scaffold(tmp_path)
        _write_adr_named(adr_dir, "0070-a.md", "accepted", "A")
        _write_adr_named(adr_dir, "0070-b.md", "accepted", "B")
        before = (adr_dir / "index.md").read_text()
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("sys.argv", ["adr-index", "--write"])

        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 1
        assert (adr_dir / "index.md").read_text() == before, (
            "the index must be left untouched rather than rewritten with a"
            " duplicate number"
        )
        assert "Refusing to write" in capsys.readouterr().err


class TestLifecycleRendering:
    """The index shows revision; the epoch report shows the clock-based epoch."""

    def test_revision_above_one_is_annotated(self, tmp_path: Path) -> None:
        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "Changed")
        path = adr_dir / "0001-stub.md"
        path.write_text(path.read_text().replace("revision: 1", "revision: 3"))
        assert "*(revision 3)*" in generate_index(tmp_path)

    def test_epoch_report_lists_epoch_and_revision(
        self, tmp_path: Path
    ) -> None:
        import datetime as dt

        from vultron.metadata.adr.index_gen import epoch_report

        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "accepted", "Old")
        report = epoch_report(tmp_path, today=dt.date(2026, 10, 20))
        assert "0001 | 3 | accepted | 1 | 2020-01-01" in report

    @pytest.mark.spec("MS-14-007")
    def test_epoch_report_counts_a_tested_dependent(
        self, tmp_path: Path
    ) -> None:
        import datetime as dt

        from vultron.metadata.adr.index_gen import epoch_report

        adr_dir = _scaffold(tmp_path)
        _write_adr(adr_dir, "0001", "proposed", "New")
        today = dt.date(2020, 1, 2)
        assert "0001 | 1 | proposed" in epoch_report(tmp_path, today=today)
        (tmp_path / "specs").mkdir(exist_ok=True)
        (tmp_path / "specs" / "t.yaml").write_text(
            "groups:\n- id: T-01\n  specs:\n  - id: T-01-001\n"
            "    adr: [ADR-0001]\n    verification: '`test/test_t.py`'\n"
        )
        (tmp_path / "test").mkdir(exist_ok=True)
        (tmp_path / "test" / "test_t.py").write_text("")
        assert "0001 | 2 | proposed" in epoch_report(tmp_path, today=today)
