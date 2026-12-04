"""Tests for the ``full_page_links`` MkDocs hook (#4092).

On the single-page edition of the Protocol Specification (``full.md``) the hook
rewrites a link to another page of the section, with a fragment, to a bare
``#fragment`` link. A fragment-less link, an ``index.md`` link, a link outside
the section and every page other than ``full.md`` are left alone.

The last class assembles the real ``full.md`` the way the build does
(``include-markdown`` first, then the hook) and checks that no cross-reference
leaves the page and that every in-page target is a heading id on it.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from html.parser import HTMLParser
from types import SimpleNamespace
from typing import Any, cast

import markdown  # Python-Markdown ships no stubs
import pytest
from markdown_exec import (
    formatter as exec_formatter,
    validator as exec_validator,
)
from mkdocs_include_markdown_plugin.event import (
    on_page_markdown as include_markdown,
)
from mkdocs_include_markdown_plugin.plugin import IncludeMarkdownPlugin

from vultron.metadata.base import mkdocs_config, repo_root
from vultron.metadata.docs.anchor_ids import anchor_ids_in
from vultron.metadata.docs.exec_page import EXEC_BUILD_ENV, EXEC_PAGE_ENV
from vultron.metadata.docs.full_page_links import (
    CATALOG_SUBDIR,
    FULL_PAGE_SRC_URI,
    on_page_markdown,
    rewrite_section_links,
)
from vultron.metadata.docs.requirement_catalog import (
    CATALOG_DIR,
    CATALOG_PAGES,
)

_HOOK_PATH = "vultron/metadata/docs/full_page_links.py"

# A rendered href into a page beside full.md, with a fragment. Python-Markdown
# leaves ``.md`` targets as written, so the href keeps the source page name.
_SIBLING_HREF = re.compile(
    r"^(?:\./)?(?P<page>(?:requirements/)?[^/#:?]+\.md)#"
)
_IN_PAGE_LINK = re.compile(r"\]\(#([^)\s]+)")


def _run(md: str, src_uri: str) -> str:
    page = SimpleNamespace(file=SimpleNamespace(src_uri=src_uri))
    return on_page_markdown(
        md,
        page=cast(Any, page),
        config=cast(Any, None),
        files=cast(Any, None),
    )


class TestRewriteSectionLinks:
    @pytest.mark.parametrize(
        "page",
        [
            "tracking-models.md",
            "./tracking-models.md",
            "annex-g-capability-shapes.md",
            "open-questions.md",
            "requirements/messages.md",
            "./requirements/index.md",
        ],
    )
    def test_same_section_link_with_fragment_is_rewritten(
        self, page: str
    ) -> None:
        md = f"See [§6 Report Management (RM) State Machine]({page}#6-rm)."
        assert rewrite_section_links(md) == (
            "See [§6 Report Management (RM) State Machine](#6-rm)."
        )

    def test_link_title_is_kept(self) -> None:
        md = '[x](layers.md#45-report-management-messages "RM messages")'
        assert rewrite_section_links(md) == (
            '[x](#45-report-management-messages "RM messages")'
        )

    @pytest.mark.parametrize(
        ("md", "expected"),
        [
            pytest.param(
                "[x](layers.md#a 'single')", "[x](#a 'single')", id="single"
            ),
            pytest.param(
                "[x](layers.md#a (paren))", "[x](#a (paren))", id="paren"
            ),
            pytest.param("[x](<layers.md#a>)", "[x](#a)", id="angle"),
            pytest.param(
                '[x]: layers.md#a "T"', '[x]: #a "T"', id="definition"
            ),
            pytest.param(
                "  [x]: <./layers.md#a>", "  [x]: #a", id="definition-angle"
            ),
            pytest.param(
                "!!! note\n\n    [x]: layers.md#a",
                "!!! note\n\n    [x]: #a",
                id="definition-in-admonition",
            ),
            pytest.param("![d](layers.md#a)", "![d](#a)", id="image"),
            pytest.param(
                "Use \\` then [y](layers.md#b) and `c`",
                "Use \\` then [y](#b) and `c`",
                id="after-escaped-backtick",
            ),
            pytest.param(
                "`a` [y](layers.md#b) `c`",
                "`a` [y](#b) `c`",
                id="between-code-spans",
            ),
        ],
    )
    def test_other_link_forms_are_rewritten(
        self, md: str, expected: str
    ) -> None:
        assert rewrite_section_links(md) == expected

    def test_every_link_on_a_line_is_rewritten(self) -> None:
        md = "[a](layers.md#a) and [b](conformance.md#b)"
        assert rewrite_section_links(md) == "[a](#a) and [b](#b)"

    @pytest.mark.parametrize(
        "md",
        [
            pytest.param("[Layers](layers.md)", id="fragment-less"),
            pytest.param("[parts](index.md#parts)", id="index-with-fragment"),
            pytest.param("[spec](index.md)", id="index"),
            pytest.param(
                "[RM](../../topics/process_models/rm/index.md#rm-states)",
                id="outside-the-section",
            ),
            pytest.param(
                "[CS](../formal_protocol/transitions.md#cs)",
                id="sibling-directory",
            ),
            pytest.param("[x](includes/table.md#a)", id="other-subdirectory"),
            pytest.param("[x](requirements/a/b.md#a)", id="below-the-catalog"),
            pytest.param("[here](#already-in-page)", id="already-in-page"),
            pytest.param("`[x](layers.md#a)`", id="inline-code"),
            pytest.param("``[x](layers.md#a)``", id="double-tick-code"),
            pytest.param(
                "```markdown\n[x](layers.md#a)\n```", id="backtick-fence"
            ),
            pytest.param(
                "    ~~~\n    [x]: layers.md#a\n    ~~~",
                id="indented-tilde-fence",
            ),
            pytest.param(
                "[ext](https://example.org/layers.md#x)", id="external"
            ),
        ],
    )
    def test_other_links_are_untouched(self, md: str) -> None:
        assert rewrite_section_links(md) == md

    def test_an_unclosed_backtick_run_does_not_backtrack(self) -> None:
        """A long run of backticks with no closing run is tried once, not
        once per tick (the match would otherwise take minutes)."""
        md = "`" * 20_000 + " [y](layers.md#b)"
        assert rewrite_section_links(md) == "`" * 20_000 + " [y](#b)"

    def test_a_link_after_a_code_block_is_still_rewritten(self) -> None:
        md = "```\n[x](layers.md#a)\n```\n\n[y](layers.md#b) `code`"
        assert rewrite_section_links(md) == (
            "```\n[x](layers.md#a)\n```\n\n[y](#b) `code`"
        )


class TestOnPageMarkdown:
    _MD = (
        "[§6 Report Management (RM) State Machine](tracking-models.md#6-rm)"
        " and [Layers](layers.md)"
    )

    def test_full_page_is_rewritten(self) -> None:
        assert _run(self._MD, FULL_PAGE_SRC_URI) == (
            "[§6 Report Management (RM) State Machine](#6-rm)"
            " and [Layers](layers.md)"
        )

    @pytest.mark.parametrize(
        "src_uri",
        [
            "reference/vultron-spec/tracking-models.md",
            "reference/vultron-spec/annex-a-single-vendor.md",
            "reference/vultron-spec/index.md",
            "reference/other/full.md",
        ],
    )
    def test_every_other_page_is_untouched(self, src_uri: str) -> None:
        assert _run(self._MD, src_uri) == self._MD


def test_hook_is_registered_in_mkdocs_yml() -> None:
    """The hook only runs if ``mkdocs.yml`` names it under ``hooks:``."""
    hooks = cast(list[str], mkdocs_config().get("hooks") or [])
    assert _HOOK_PATH in hooks, (
        f"{_HOOK_PATH} is not under hooks: in mkdocs.yml"
    )


# Enough of the site's Markdown extensions for headings to render with the ids
# the build gives them: ``toc`` makes the ids, and ``superfences`` keeps a
# ``#`` line inside a fenced (or exec) block from reading as a heading. The
# ``python`` fence is markdown-exec's, as its plugin registers it in the
# build, so an exec block (a requirement callout) parses and runs; without it
# the block's attributes do not parse and the fence swallows the headings
# after it.
_HEADING_EXTENSIONS = [
    "toc",
    "attr_list",
    "md_in_html",
    "admonition",
    "def_list",
    "footnotes",
    "tables",
    "pymdownx.details",
    "pymdownx.superfences",
    "pymdownx.tabbed",
]

_HEADING_EXTENSION_CONFIGS = {
    "pymdownx.superfences": {
        "custom_fences": [
            {
                "name": "python",
                "class": "python",
                "validator": exec_validator,
                "format": exec_formatter,
            }
        ]
    }
}

_DOCS_DIR = repo_root() / "docs"


class _Hrefs(HTMLParser):
    """Collect every ``<a href>`` in rendered HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.hrefs.append(href)


@dataclass(frozen=True)
class _FullPage:
    """``full.md`` before and after the hook, and the rewritten page's HTML."""

    assembled: str
    rewritten: str
    html: str


@pytest.fixture(scope="module")
def full_page() -> _FullPage:
    """``full.md`` as the build hands it to Python-Markdown: assembled by
    ``include-markdown`` (with the site's options), then rewritten by the
    hook, then rendered with enough extensions to give headings their ids."""
    plugin = IncludeMarkdownPlugin()
    options = next(
        entry["include-markdown"]
        for entry in cast(list[Any], mkdocs_config()["plugins"])
        if isinstance(entry, dict) and "include-markdown" in entry
    )
    errors, _ = plugin.load_config(options)
    assert not errors, errors
    src = _DOCS_DIR / FULL_PAGE_SRC_URI
    page = SimpleNamespace(file=SimpleNamespace(abs_src_path=str(src)))
    assembled = include_markdown(
        src.read_text(encoding="utf-8"),
        cast(Any, page),
        str(_DOCS_DIR),
        plugin=plugin,
    )
    rewritten = _run(assembled, FULL_PAGE_SRC_URI)
    # The exec_page hook's records of the page and the build, which the
    # callouts read. With no build id each of the page's callouts walked
    # `test/` again to key its not-yet-implemented markers: 143 walks, over
    # half the fixture's cost (#6855). A build reads the tree once.
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(EXEC_PAGE_ENV, FULL_PAGE_SRC_URI)
        patch.setenv(EXEC_BUILD_ENV, f"test-full-page-{uuid.uuid4()}")
        html = markdown.markdown(
            rewritten,
            extensions=_HEADING_EXTENSIONS,
            extension_configs=_HEADING_EXTENSION_CONFIGS,
        )
    return _FullPage(assembled, rewritten, html)


def _hrefs(html: str) -> list[str]:
    parser = _Hrefs()
    parser.feed(html)
    parser.close()
    return parser.hrefs


# The `full_page` fixture assembles and renders the whole single-page
# specification: 13.2s of setup measured on an idle 16-core host here, 16.2s
# and 21.0s on others (#5657). That is 4x to 7x the slowest test the 30s unit
# ceiling was sized from, so it had under 1.5x headroom and tripped under load
# — in setup, where a trip aborts the whole run with INTERNALERROR rather than
# failing one test, or leaves the class's tests reporting ERROR as if the pages
# were wrong. The explicit ceiling is the integration tier's 120s
# (`INTEGRATION_TIMEOUT_SECONDS`, sized from measured cost under load), which
# an explicit mark gets without moving the class out of the default run; the
# tier itself is unchanged, because the class exercises no HTTP stack. Lower it
# if the fixture is ever made cheap. See `notes/testing-pitfalls.md`
# § "Per-Test Timeout Guardrail".
#
# Made cheaper in #6855: the render now runs under a build id, as in a real
# build, so its 143 callouts read `test/` once rather than once each (7.6 s
# alone, from about 13 s), and the `xdist_group` keeps the class on one
# worker, so a run renders the page once: `--dist loadgroup` had spread the
# class over three workers, and each rendered it (26-28 s each under load).
@pytest.mark.timeout(120)
@pytest.mark.xdist_group("full_page_render")
class TestAssembledFullPage:
    def test_the_hook_rewrites_cross_references(
        self, full_page: _FullPage
    ) -> None:
        """Non-vacuity (DF-09-009): the page has cross-references to rewrite,
        so the checks below are not passing on a page with none."""
        before = set(_IN_PAGE_LINK.findall(full_page.assembled))
        after = set(_IN_PAGE_LINK.findall(full_page.rewritten))
        assert after - before, "the hook rewrote no link on full.md"

    def test_no_href_leaves_for_a_part_page(
        self, full_page: _FullPage
    ) -> None:
        """Judged on the rendered ``href``s, not on the hook's own grammar:
        any link into a page beside ``full.md`` other than ``index.md``, with
        a fragment, is a cross-reference that still leaves the page."""
        leaving = sorted(
            href
            for href in _hrefs(full_page.html)
            if (m := _SIBLING_HREF.match(href)) and m["page"] != "index.md"
        )
        assert not leaving, f"full.md still links off-page: {leaving}"

    def test_exec_blocks_render(self, full_page: _FullPage) -> None:
        """The requirement callouts ran, so the ids checked below are the
        page's as built, not a page whose exec fences failed to parse."""
        assert 'class="admonition info"' in full_page.html
        assert "vm-10-001" in full_page.html

    @pytest.mark.spec("DF-12-001", "DF-12-002")
    def test_catalog_is_in_document_order(self, full_page: _FullPage) -> None:
        """§14 Requirements Catalog sits between §13 Conformance and §15,
        each catalog page's subsection in placement-table order, and its rows
        are on the page, so in-page requirement links have a target."""
        md = full_page.assembled
        headings = [
            "## 13. Conformance",
            "## 14. Requirements Catalog",
            *(
                f"### 14.{n} {page.title}\n"
                for n, page in enumerate(CATALOG_PAGES, start=1)
            ),
            "## 15. IANA and Namespace Considerations",
        ]
        offsets = [md.find(h) for h in headings]
        assert -1 not in offsets, [
            h for h, o in zip(headings, offsets, strict=True) if o == -1
        ]
        assert offsets == sorted(offsets)
        ids = anchor_ids_in(full_page.html)
        assert {
            "vm-10-001",
            "id-01-001",
            "protocol-vm",
            "foundation-vm",
        } <= ids

    def test_every_in_page_target_is_a_unique_heading_id(
        self, full_page: _FullPage
    ) -> None:
        """A rewritten link must land on its heading: the id must exist, and
        no duplicate heading may share it (a duplicate gains a ``_1`` suffix,
        so the bare link would land on the first copy)."""
        targets = {
            href[1:] for href in _hrefs(full_page.html) if href[:1] == "#"
        }
        ids = anchor_ids_in(full_page.html)
        assert not sorted(targets - ids), "dead in-page anchors"
        duplicated = sorted(t for t in targets if f"{t}_1" in ids)
        assert not duplicated, f"ambiguous in-page anchors: {duplicated}"


def test_catalog_subdir_matches_the_placement_table() -> None:
    """The hook restates the catalog's directory; the two must agree."""
    assert (
        f"reference/vultron-spec/{CATALOG_SUBDIR}".rstrip("/") == CATALOG_DIR
    )


def test_full_page_source_exists() -> None:
    """The hook keys on this path; a move would silently disable it."""
    assert (_DOCS_DIR / FULL_PAGE_SRC_URI).is_file()
