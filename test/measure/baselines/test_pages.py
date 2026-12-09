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

"""The desiderata catalog's generated docs: one command builds them, and a
check fails when the committed ones are stale (#6990 AC-3, ADR-0128)."""

from pathlib import Path

import pytest

from vultron.measure.baselines import (
    CONTESTED,
    DEFENSIVE,
    EXTENDED,
    ORIGINAL,
    Desideratum,
    Theme,
)
from vultron.measure.baselines.pages import (
    CATALOG,
    KIND,
    ROOT,
    THEME_FRAGMENTS,
    WRITE_COMMAND,
    built_fragments,
    main,
    stale_fragments,
)
from vultron.metadata.base import excluded_docs_spec, mkdocs_config

_CATALOG = (*ORIGINAL, *EXTENDED, *DEFENSIVE)


def _rows(text: str) -> list[list[str]]:
    """The body rows of the fragment's only table."""
    rows = [line for line in text.splitlines() if line.startswith("| ")]
    return [[c.strip() for c in row.split("|")[1:-1]] for row in rows[1:]]


def _notation(cell: str) -> str:
    """The notation a desideratum cell prints, less any contested mark."""
    return cell.split(" (contested", maxsplit=1)[0]


def test_the_command_writes_every_fragment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--write", "--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert set(built_fragments()) == {CATALOG, *THEME_FRAGMENTS.values()}
    for path, text in built_fragments().items():
        assert (tmp_path / path).read_text(encoding="utf-8") == text
        assert f"wrote {path}" in out
    assert main(["--check", "--root", str(tmp_path)]) == 0


def test_the_check_names_a_stale_or_missing_fragment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--write", "--root", str(tmp_path)])
    capsys.readouterr()
    (tmp_path / CATALOG).write_text("edited by hand\n", encoding="utf-8")
    embargo = THEME_FRAGMENTS[Theme.EMBARGO]
    (tmp_path / embargo).unlink()
    assert main(["--check", "--root", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert f"stale: {CATALOG}; run {WRITE_COMMAND}" in err
    assert f"stale: {embargo}" in err
    assert str(THEME_FRAGMENTS[Theme.DEFENSE]) not in err


def test_the_check_names_a_fragment_the_command_no_longer_builds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A fragment a renamed theme left behind is named, though no page
    includes it and the docs build skips it."""
    main(["--write", "--root", str(tmp_path)])
    capsys.readouterr()
    old = CATALOG.parent / "_desiderata_multi_party.md"
    (tmp_path / old).write_text("old\n", encoding="utf-8")
    assert main(["--check", "--root", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert f"leftover: {old}; no longer built, delete it" in err
    assert "stale:" not in err
    assert stale_fragments(tmp_path) == [old]


def test_the_committed_fragments_are_current() -> None:
    """The committed fragments equal what the command builds from the
    current catalog; run the command if not."""
    assert stale_fragments() == [], f"run {WRITE_COMMAND}"


def test_the_catalog_lists_every_desideratum_by_theme() -> None:
    rows = _rows(built_fragments()[CATALOG])
    assert len(rows) == len(_CATALOG)
    themes = [row[1] for row in rows]
    assert themes == sorted(themes, key=[t.value for t in Theme].index)
    by_notation = {d.notation: d for d in _CATALOG}
    for row in rows:
        d = by_notation[_notation(row[0])]
        assert row[1:] == [d.theme.value, KIND, d.model.value, d.origin.value]


@pytest.mark.parametrize("theme", list(Theme))
def test_each_theme_fragment_holds_that_themes_desiderata(
    theme: Theme,
) -> None:
    rows = _rows(built_fragments()[THEME_FRAGMENTS[theme]])
    assert [_notation(row[0]) for row in rows] == [
        d.notation for d in _CATALOG if d.theme is theme
    ]


_CONTESTED = sorted(CONTESTED, key=lambda d: d.notation)


@pytest.mark.parametrize(
    "contested", _CONTESTED, ids=[d.notation for d in _CONTESTED]
)
def test_a_contested_desideratum_is_marked_outside_every_scope(
    contested: Desideratum,
) -> None:
    text = built_fragments()[THEME_FRAGMENTS[contested.theme]]
    assert f"{contested.notation} (contested, outside every scope)" in text


def test_a_theme_fragment_is_named_for_its_theme() -> None:
    for theme, path in THEME_FRAGMENTS.items():
        assert path.name == f"_desiderata_{theme.name.lower()}.md"
        assert path.parent == CATALOG.parent


def test_no_fragment_is_built_as_a_page_of_its_own() -> None:
    """A fragment reaches a reader only through the page that includes it,
    so the docs build leaves it out (``exclude_docs``)."""
    excluded = excluded_docs_spec(mkdocs_config(ROOT))
    for path in built_fragments():
        assert excluded.match_file(path.relative_to("docs").as_posix()), path


def _includers(fragment: Path) -> list[str]:
    """The pages beside *fragment* that ``include-markdown`` it."""
    directive = f'{{% include-markdown "./{fragment.name}" %}}'
    return sorted(
        page.name
        for page in (ROOT / fragment.parent).glob("*.md")
        if not page.name.startswith("_")
        and directive in page.read_text(encoding="utf-8")
    )


def test_the_catalog_reaches_a_reader_through_its_page() -> None:
    """The catalog is excluded as a page, so a page must include it."""
    assert _includers(CATALOG) == ["what_makes_a_case_go_well.md"]


#: Each theme's page, the one page that includes its slice of the catalog.
_THEME_PAGES = {
    Theme.DEFENSE: "defense_before_exposure.md",
    Theme.AWARENESS: "awareness_before_exposure.md",
    Theme.WARNING: "warning_before_harm.md",
    Theme.EMBARGO: "embargo_desiderata.md",
    Theme.HANDLING: "handling_and_completion.md",
}


@pytest.mark.parametrize("theme", list(Theme))
def test_each_theme_fragment_reaches_a_reader_through_its_theme_page(
    theme: Theme,
) -> None:
    """Each theme's slice is included by exactly one page, its own theme's."""
    assert _includers(THEME_FRAGMENTS[theme]) == [_THEME_PAGES[theme]]
