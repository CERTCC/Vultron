"""Tests for vultron.metadata.docs.whats_new (issue #3144).

The "What's New" page auto-generates a list of recently-added docs pages.
The original implementation emitted root-absolute links (``/reference/...``),
which drop the ``/Vultron/`` base-path prefix on the deployed site and 404.

markdown-exec output is NOT processed by MkDocs' relative-link treeprocessor,
so links must already be the final built URL. These tests pin the renderer to
directory-style *relative* URLs (``../../reference/quick_reference/``), which
resolve correctly both on the deployed sub-path and under ``mkdocs serve``.
"""

from pathlib import Path

import pytest

from vultron.metadata.docs.whats_new import (
    NO_PAGES_MESSAGE,
    keep_existing_pages,
    render_recent_pages,
)


def test_render_recent_pages_emits_relative_dir_url_not_root_absolute() -> (
    None
):
    """Links must be page-relative directory URLs, never root-absolute (#3144)."""
    out = render_recent_pages(["docs/reference/quick_reference.md"])
    # The regression: no leading-slash / root-absolute href.
    assert "](/" not in out
    # markdown-exec output is not rewritten by MkDocs, so the link must already
    # be the final directory-style URL, relative to docs/about/whats_new.md.
    assert "](../../reference/quick_reference/)" in out
    # A .md source link would be emitted verbatim and 404 — never emit one.
    assert ".md)" not in out


def test_render_recent_pages_links_to_adr_page() -> None:
    out = render_recent_pages(["docs/adr/0019-case-log.md"])
    assert "](../../adr/0019-case-log/)" in out


def test_render_recent_pages_index_page_collapses_to_directory() -> None:
    out = render_recent_pages(["docs/reference/index.md"])
    assert "](../../reference/)" in out


def test_render_recent_pages_readme_collapses_to_directory() -> None:
    """MkDocs serves README.md as the directory index, like index.md."""
    out = render_recent_pages(["docs/adr/archived/README.md"])
    assert "](../../adr/archived/)" in out


def test_render_recent_pages_excludes_draft_pages() -> None:
    """draft-*.md are dropped by mkdocs draft_docs and would 404 (#3144)."""
    out = render_recent_pages(
        [
            "docs/reference/draft-vultron-replication-spec.md",
            "docs/reference/quick_reference.md",
        ]
    )
    assert "draft-vultron-replication-spec" not in out
    assert "quick_reference" in out


def test_render_recent_pages_excludes_all_draft_prefixed() -> None:
    """No draft_docs negations remain, so every ``draft-*`` page is excluded.

    ``reference/draft-vultron-spec.md`` used to be negated in mkdocs.yml
    ``draft_docs`` and therefore built; it was replaced by
    ``reference/vultron-spec/`` in #3255 and the negation removed.
    """
    out = render_recent_pages(
        [
            "docs/reference/draft-vultron-spec.md",
            "docs/reference/quick_reference.md",
        ]
    )
    assert "draft-vultron-spec" not in out
    assert "quick_reference" in out


def test_render_recent_pages_excludes_developer_tree() -> None:
    """developer/ pages are draft_docs (DOCBW-03-004) — excluded from prod build."""
    out = render_recent_pages(
        [
            "docs/developer/how-to/build.md",
            "docs/reference/quick_reference.md",
        ]
    )
    assert "developer/how-to/build" not in out
    assert "quick_reference" in out


def test_render_recent_pages_excludes_the_withheld_namespace() -> None:
    """`ns/` is draft_docs since #3549, so linking to it 404s.

    This is the regression that shipped: `ns/` was added to `draft_docs` while
    this module carried a hand-maintained mirror of that list, so the rendered
    entry linked to `../../ns/` after the page stopped being built. `--strict`
    could not see it — the list is emitted by a `markdown-exec` block, whose links
    MkDocs never parses. `docs-links` now catches that shape in the built site.
    """
    out = render_recent_pages(
        [
            "docs/ns/index.md",
            "docs/reference/quick_reference.md",
        ]
    )
    assert "ns/" not in out
    assert "quick_reference" in out


def test_render_recent_pages_includes_a_not_in_nav_page() -> None:
    """`not_in_nav` is not `draft_docs`: those pages are built and linkable.

    The ontology tombstone is the case that matters — #3551 keeps it answering a
    live URL while removing it from the nav, so excluding it here would hide a
    page that does exist.
    """
    out = render_recent_pages(["docs/reference/ontology/index.md"])
    assert "](../../reference/ontology/)" in out


def test_publication_filter_is_derived_from_mkdocs_yml(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The exclusion set is read from mkdocs.yml, not mirrored in this module.

    Pins the mechanism rather than today's values: a page excluded only because
    `mkdocs.yml` says so must become published when that config no longer does.
    Without this, the filter could silently regress to a hardcoded list that
    happens to produce the same answers now and drifts on the next config edit.
    """
    from vultron.metadata.docs import whats_new

    whats_new._unpublished_spec.cache_clear()
    monkeypatch.setattr(
        whats_new, "mkdocs_config", lambda *a, **k: {"draft_docs": "ns/\n"}
    )
    try:
        # Declared draft in the stub config -> unpublished.
        assert not whats_new._is_published("docs/ns/index.md")
        # Absent from the stub config -> published, even though the real
        # mkdocs.yml drafts it. Proves the answer tracks the config.
        assert whats_new._is_published("docs/developer/how-to/build.md")
    finally:
        whats_new._unpublished_spec.cache_clear()


def test_render_recent_pages_docs_root_index_does_not_crash() -> None:
    """docs/index.md collapses to "" — relpath must not raise (#3144)."""
    out = render_recent_pages(["docs/index.md"])
    # From docs/about/whats_new.md up to the docs root is ../../ (two levels).
    assert "](../../)" in out
    assert "[Home]" in out


def test_render_recent_pages_index_title_uses_directory_name() -> None:
    """Index/README pages are titled after their directory, not "Index"/"Readme"."""
    out = render_recent_pages(
        ["docs/reference/index.md", "docs/adr/archived/README.md"]
    )
    assert "[Reference]" in out
    assert "[Archived]" in out
    assert "[Index]" not in out
    assert "[Readme]" not in out


def test_render_recent_pages_self_link_is_relative() -> None:
    out = render_recent_pages(["docs/about/whats_new.md"])
    assert "](./)" in out


def test_render_recent_pages_humanizes_title() -> None:
    out = render_recent_pages(["docs/reference/quick_reference.md"])
    assert "[Quick Reference]" in out


def test_render_recent_pages_empty_returns_placeholder() -> None:
    assert render_recent_pages([]) == NO_PAGES_MESSAGE


def test_render_recent_pages_filters_non_navigable() -> None:
    """Underscore-prefixed and includes/ paths are excluded from nav."""
    out = render_recent_pages(
        [
            "docs/howto/activitypub/activities/_demo_prerequisites.md",
            "docs/includes/normative.md",
            "docs/reference/quick_reference.md",
        ]
    )
    assert "_demo_prerequisites" not in out
    assert "normative" not in out
    assert "quick_reference" in out


def test_keep_existing_pages_drops_renamed_or_deleted(tmp_path: Path) -> None:
    """git reports the pre-rename path; if the file is gone its link 404s (#3144)."""
    (tmp_path / "docs" / "adr").mkdir(parents=True)
    (tmp_path / "docs" / "adr" / "0019-new-name.md").write_text("x")

    kept = keep_existing_pages(
        [
            "docs/adr/0019-old-name.md",  # renamed away — must be dropped
            "docs/adr/0019-new-name.md",  # exists — kept
            "",  # blank line from git output — ignored
        ],
        repo_root=tmp_path,
    )

    assert kept == ["docs/adr/0019-new-name.md"]


def test_render_recent_pages_sorts_and_dedups() -> None:
    out = render_recent_pages(
        [
            "docs/reference/b.md",
            "docs/reference/a.md",
            "docs/reference/a.md",
        ]
    )
    assert out.count("](../../reference/a/)") == 1
    assert out.index("reference/a/") < out.index("reference/b/")
