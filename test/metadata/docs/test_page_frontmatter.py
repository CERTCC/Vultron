"""Tests for the ``docs/`` page declaration validator.

It checks ``stakeholder_type``, ``level``, ``page_type`` and ``subject``.

Requirements: DF-11-001, DF-11-003, DF-11-010, DF-11-012, DF-11-018, DF-11-027,
DF-11-033, DF-11-036, DF-11-025, DF-11-026, DF-09-009; the failures are
attributed per MS-17-001.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from vultron.metadata.base import repo_root
from vultron.metadata.docs.page_frontmatter import (
    check as page_frontmatter_check,
    check_docs_frontmatter,
    classify_docs_tree,
    main,
)
from vultron.metadata.docs.page_schema import (
    ALL_STAKEHOLDERS,
    LEVELS,
    PageFrontmatter,
    PageType,
    StakeholderType,
    Subject,
    WorkingRecordFrontmatter,
    is_working_record,
)
from vultron.metadata.file_loading import (
    MetadataLoadError,
    MetadataLoadErrors,
    validate,
)

_EVERY_TYPE = [member.value for member in StakeholderType]


def _page(
    stakeholder_type: str | None = None,
    level: str | None = None,
    page_type: str | None = None,
    subject: str | None = None,
) -> str:
    lines = ["title: T"]
    if stakeholder_type is not None:
        lines.append(f"stakeholder_type: {stakeholder_type}")
    if level is not None:
        lines.append(f"level: {level}")
    if page_type is not None:
        lines.append(f"page_type: {page_type}")
    if subject is not None:
        lines.append(f"subject: {subject}")
    return "---\n" + "\n".join(lines) + "\n---\n# T\n"


# ---------------------------------------------------------------------------
# Schema (AC-1, AC-1a, AC-1b, AC-3, AC-6)
# ---------------------------------------------------------------------------


@pytest.mark.spec("DF-11-001")
class TestPageSchema:
    def test_valid_page(self) -> None:
        page = validate(
            PageFrontmatter,
            {
                "stakeholder_type": ["cvd-practitioner"],
                "level": 200,
                "page_type": "how-to",
                "subject": "protocol",
            },
        )
        assert page.stakeholder_type == [StakeholderType.CVD_PRACTITIONER]
        assert page.level == 200

    @pytest.mark.spec("DF-11-027")
    def test_bare_all(self) -> None:
        page = validate(
            PageFrontmatter,
            {
                "stakeholder_type": "ALL",
                "level": 100,
                "page_type": "routing",
                "subject": "neutral",
            },
        )
        assert page.stakeholder_type == ALL_STAKEHOLDERS

    def test_two_member_list(self) -> None:
        page = validate(
            PageFrontmatter,
            {
                "stakeholder_type": [
                    "platform-developer",
                    "project-contributor",
                ],
                "level": 300,
                "page_type": "reference",
                "subject": "implementation",
            },
        )
        assert len(page.stakeholder_type) == 2

    @pytest.mark.parametrize("level", [150, 0, 600, "100", 100.0, True])
    def test_level_off_the_ladder(self, level: object) -> None:
        with pytest.raises(
            MetadataLoadError, match=r"level: .*must be one of"
        ):
            validate(
                PageFrontmatter,
                {"stakeholder_type": ["cvd-practitioner"], "level": level},
            )

    def test_unknown_member(self) -> None:
        with pytest.raises(
            MetadataLoadError, match="unknown stakeholder type vendor"
        ):
            validate(
                PageFrontmatter, {"stakeholder_type": ["vendor"], "level": 100}
            )

    @pytest.mark.spec("DF-11-027")
    def test_list_naming_every_type_is_rejected(self) -> None:
        """``ALL`` is the only spelling of every type (AC-1a)."""
        with pytest.raises(MetadataLoadError, match="bare scalar ALL instead"):
            validate(
                PageFrontmatter,
                {"stakeholder_type": _EVERY_TYPE, "level": 100},
            )

    @pytest.mark.spec("DF-11-027")
    def test_bracketed_all_is_rejected(self) -> None:
        with pytest.raises(MetadataLoadError, match="not a list containing"):
            validate(
                PageFrontmatter, {"stakeholder_type": ["ALL"], "level": 100}
            )

    @pytest.mark.parametrize(
        "value",
        ["cvd-practitioner", [], ["cvd-practitioner", "cvd-practitioner"], 3],
        ids=["scalar-member", "empty", "duplicate", "number"],
    )
    def test_other_malformed_stakeholder_types(
        self, value: int | list[str] | str
    ) -> None:
        with pytest.raises(MetadataLoadError, match="stakeholder_type: "):
            validate(
                PageFrontmatter, {"stakeholder_type": value, "level": 100}
            )

    @pytest.mark.parametrize(
        "missing", ["stakeholder_type", "level", "page_type", "subject"]
    )
    def test_missing_key(self, missing: str) -> None:
        data = {
            "stakeholder_type": ["cvd-practitioner"],
            "level": 100,
            "page_type": "explanation",
            "subject": "neutral",
        }
        del data[missing]
        with pytest.raises(MetadataLoadError, match=f"{missing}: Field"):
            validate(PageFrontmatter, data)

    def test_members_are_importable_for_the_fragment_generator(self) -> None:
        """AC-1b: #3527 reads the vocabulary from here, not a second copy."""
        assert set(_EVERY_TYPE) == {
            "cvd-practitioner",
            "platform-developer",
            "process-researcher",
            "project-contributor",
        }
        assert LEVELS == (100, 200, 300, 400, 500)


@pytest.mark.spec("DF-11-018")
class TestPageTypeSchema:
    _AUDIENCE = {
        "stakeholder_type": ["cvd-practitioner"],
        "level": 100,
        "subject": "neutral",
    }

    def test_the_five_page_types(self) -> None:
        assert [member.value for member in PageType] == [
            "tutorial",
            "how-to",
            "explanation",
            "reference",
            "routing",
        ]

    @pytest.mark.parametrize("value", [member.value for member in PageType])
    def test_every_page_type_is_accepted(self, value: str) -> None:
        page = validate(
            PageFrontmatter, {**self._AUDIENCE, "page_type": value}
        )
        assert page.page_type == PageType(value)

    @pytest.mark.parametrize(
        "value",
        ["howto", "Reference", "", ["reference"], None, 1],
        ids=["near-miss", "case", "empty", "list", "null", "number"],
    )
    def test_anything_else_is_rejected(self, value: object) -> None:
        with pytest.raises(
            MetadataLoadError, match=r"page_type: .*must be one of tutorial"
        ):
            validate(PageFrontmatter, {**self._AUDIENCE, "page_type": value})


@pytest.mark.spec("DF-11-025")
class TestSubjectSchema:
    _DECLARED = {
        "stakeholder_type": ["platform-developer"],
        "level": 300,
        "page_type": "reference",
    }

    def test_the_three_subjects(self) -> None:
        assert [member.value for member in Subject] == [
            "protocol",
            "implementation",
            "neutral",
        ]

    @pytest.mark.parametrize("value", [member.value for member in Subject])
    def test_every_subject_is_accepted(self, value: str) -> None:
        page = validate(PageFrontmatter, {**self._DECLARED, "subject": value})
        assert page.subject == Subject(value)

    @pytest.mark.parametrize(
        "value",
        ["Protocol", "impl", "", ["protocol"], None, 1],
        ids=["case", "near-miss", "empty", "list", "null", "number"],
    )
    def test_anything_else_is_rejected(self, value: object) -> None:
        with pytest.raises(
            MetadataLoadError, match=r"subject: .*must be one of protocol"
        ):
            validate(PageFrontmatter, {**self._DECLARED, "subject": value})


@pytest.mark.spec("DF-11-012")
class TestWorkingRecordSchema:
    def test_project_contributor_with_no_level(self) -> None:
        record = validate(
            WorkingRecordFrontmatter,
            {"stakeholder_type": ["project-contributor"]},
        )
        assert record.level is None

    @pytest.mark.spec("DF-11-033")
    @pytest.mark.parametrize("level", [100, None], ids=["value", "null"])
    def test_any_declared_level_is_rejected(self, level: int | None) -> None:
        with pytest.raises(
            MetadataLoadError, match="must not declare a level"
        ):
            validate(
                WorkingRecordFrontmatter,
                {"stakeholder_type": ["project-contributor"], "level": level},
            )

    @pytest.mark.parametrize(
        "value", [["cvd-practitioner"], "ALL"], ids=["other", "all"]
    )
    def test_other_audiences_are_rejected(
        self, value: list[str] | str
    ) -> None:
        with pytest.raises(MetadataLoadError, match="must declare"):
            validate(WorkingRecordFrontmatter, {"stakeholder_type": value})

    @pytest.mark.spec("DF-11-036")
    @pytest.mark.parametrize(
        "page_type", ["reference", None], ids=["value", "null"]
    )
    def test_any_declared_page_type_is_rejected(
        self, page_type: str | None
    ) -> None:
        with pytest.raises(
            MetadataLoadError, match="must not declare a page_type"
        ):
            validate(
                WorkingRecordFrontmatter,
                {
                    "stakeholder_type": ["project-contributor"],
                    "page_type": page_type,
                },
            )

    @pytest.mark.spec("DF-11-026")
    @pytest.mark.parametrize(
        "subject", ["implementation", None], ids=["value", "null"]
    )
    def test_any_declared_subject_is_rejected(
        self, subject: str | None
    ) -> None:
        with pytest.raises(
            MetadataLoadError, match="must not declare a subject"
        ):
            validate(
                WorkingRecordFrontmatter,
                {
                    "stakeholder_type": ["project-contributor"],
                    "subject": subject,
                },
            )

    def test_missing_stakeholder_type_is_still_a_finding(self) -> None:
        with pytest.raises(MetadataLoadError, match="stakeholder_type: Field"):
            validate(WorkingRecordFrontmatter, {})


@pytest.mark.spec("DF-11-003")
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("adr/0001-x.md", True),
        ("adr/archived/0015-x.md", True),
        ("developer/a/b.md", True),
        ("reference/case_states/state_x.md", True),
        ("reference/code/api/x.md", True),
        ("topics/behavior_logic/rm_bt.md", True),
        ("topics/behavior_logic/index.md", False),
        ("topics/behavior_logic/use-cases/x_bt.md", False),
        ("reference/codebase_notes.md", False),
        ("tutorials/index.md", False),
        ("about/contributing.md", True),
        ("about/faq.md", False),
        ("reference/specs/process.md", True),
        ("reference/specs/project.md", True),
        ("reference/specs/protocol.md", False),
        ("reference/behaviors/rm_handlers.md", True),
        ("reference/ontology/index.md", True),
        ("reference/user_stories/story_2022_001.md", True),
        ("reference/user_stories/traceability.md", True),
        ("reference/user_stories/index.md", False),
    ],
)
def test_working_record_patterns(path: str, expected: bool) -> None:
    assert is_working_record(path) is expected


# ---------------------------------------------------------------------------
# Loader (AC-2, AC-3, AC-3a, AC-3b, AC-5)
# ---------------------------------------------------------------------------


def _repo(
    tmp_path: Path,
    files: dict[str, str],
    nav: list[str] | None = None,
    auto_append: list[str] | None = None,
    not_in_nav: str = "adr/**\n",
    exclude_docs: str | None = None,
) -> Path:
    """Build a minimal checkout: ``mkdocs.yml`` plus ``docs/`` files.

    ``not_in_nav`` defaults to covering ``adr/``, where these tests put their
    working-record pages, so only a test about nav placement has to think
    about it.
    """
    config: dict[str, object] = {"nav": nav or [], "not_in_nav": not_in_nav}
    if exclude_docs:
        config["exclude_docs"] = exclude_docs
    if auto_append:
        config["markdown_extensions"] = [
            {"pymdownx.snippets": {"auto_append": auto_append}}
        ]
    (tmp_path / "mkdocs.yml").write_text(yaml.safe_dump(config))
    for rel, text in files.items():
        path = tmp_path / "docs" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


_READER = _page("[cvd-practitioner]", "100", "explanation", "neutral")
_RECORD = _page("[project-contributor]")


@pytest.mark.spec("DF-11-001")
class TestCheck:
    def test_valid_tree_passes(self, tmp_path: Path) -> None:
        root = _repo(
            tmp_path,
            {"index.md": _READER, "adr/0001-x.md": _RECORD},
            nav=["index.md"],
        )

        result = check_docs_frontmatter(root)

        assert (result.reader_pages, result.working_record_pages) == (1, 1)

    @pytest.mark.spec("DF-11-003")
    def test_working_record_page_in_the_nav_fails(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {"index.md": _READER, "adr/0001-x.md": _RECORD},
            nav=["index.md", "adr/0001-x.md"],
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        (failure,) = info.value.failures
        assert failure.path == "docs/adr/0001-x.md"
        assert "listed in the mkdocs.yml nav" in str(failure)
        assert "DF-11-003" in str(failure)

    @pytest.mark.spec("DF-11-003")
    def test_working_record_page_matched_by_no_pattern_fails(
        self, tmp_path: Path
    ) -> None:
        """Absent from the nav alone makes ``--strict`` warn on the omission."""
        root = _repo(
            tmp_path,
            {"index.md": _READER, "adr/0001-x.md": _RECORD},
            nav=["index.md"],
            not_in_nav="",
        )

        with pytest.raises(MetadataLoadErrors, match="not matched by"):
            check_docs_frontmatter(root)

    @pytest.mark.spec("DF-11-003")
    def test_not_in_nav_is_matched_as_mkdocs_matches_it(
        self, tmp_path: Path
    ) -> None:
        """A pattern with no slash matches at any depth, as in gitignore."""
        root = _repo(
            tmp_path,
            {"index.md": _READER, "adr/sub/0001-x.md": _RECORD},
            nav=["index.md"],
            not_in_nav="0001-*.md\n",
        )

        check_docs_frontmatter(root)

    @pytest.mark.spec("DF-11-003")
    def test_reader_facing_page_needs_no_pattern(self, tmp_path: Path) -> None:
        root = _repo(tmp_path, {"index.md": _READER}, not_in_nav="")

        assert check_docs_frontmatter(root).reader_pages == 1

    @pytest.mark.spec("DF-11-012")
    def test_nav_and_declaration_faults_are_both_reported(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {"adr/0001-x.md": _page("[project-contributor]", "100")},
            nav=["adr/0001-x.md"],
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        messages = [str(f) for f in info.value.failures]
        assert len(messages) == 2
        assert "listed in the mkdocs.yml nav" in messages[0]
        assert "must not declare a level" in messages[1]

    @pytest.mark.spec("MS-17-001")
    def test_yaml_fault_names_path_line_and_column(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path, {"index.md": "---\ntitle: a: b\n---\n"}, nav=["index.md"]
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        (failure,) = info.value.failures
        assert failure.location == "docs/index.md:2:9"

    @pytest.mark.spec("MS-17-001")
    def test_schema_fault_names_the_key_line(self, tmp_path: Path) -> None:
        root = _repo(
            tmp_path,
            {
                "index.md": _page(
                    "[cvd-practitioner]", "150", "reference", "neutral"
                )
            },
            nav=["index.md"],
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        assert str(info.value.failures[0]).startswith(
            "docs/index.md:4 — level"
        )

    def test_every_failure_is_reported(self, tmp_path: Path) -> None:
        root = _repo(
            tmp_path,
            {
                "a.md": _page("[vendor]", "100", "reference"),
                "b.md": _page("[cvd-practitioner]", page_type="reference"),
            },
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        assert [f.path for f in info.value.failures] == [
            "docs/a.md",
            "docs/b.md",
        ]

    @pytest.mark.spec("DF-11-033")
    def test_working_record_page_with_a_level_fails(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path, {"adr/0001-x.md": _page("[project-contributor]", "100")}
        )

        with pytest.raises(
            MetadataLoadErrors, match="must not declare a level"
        ):
            check_docs_frontmatter(root)

    @pytest.mark.spec("DF-11-018")
    def test_reader_facing_page_without_a_page_type_fails(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {
                "index.md": _page(
                    "[cvd-practitioner]", "100", subject="neutral"
                )
            },
            nav=["index.md"],
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        (failure,) = info.value.failures
        assert str(failure) == "docs/index.md — page_type: Field required"

    @pytest.mark.spec("DF-11-025")
    def test_reader_facing_page_without_a_subject_fails(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {"index.md": _page("[cvd-practitioner]", "100", "reference")},
            nav=["index.md"],
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        (failure,) = info.value.failures
        assert str(failure) == "docs/index.md — subject: Field required"

    @pytest.mark.spec("DF-11-026")
    def test_working_record_page_with_a_subject_fails(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {
                "adr/0001-x.md": _page(
                    "[project-contributor]", subject="protocol"
                )
            },
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        (failure,) = info.value.failures
        assert failure.location == "docs/adr/0001-x.md:4"
        assert "must not declare a subject" in failure.detail

    @pytest.mark.spec("DF-11-036")
    def test_working_record_page_with_a_page_type_fails(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {
                "adr/0001-x.md": _page(
                    "[project-contributor]", page_type="reference"
                )
            },
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        (failure,) = info.value.failures
        assert failure.location == "docs/adr/0001-x.md:4"
        assert "must not declare a page_type" in failure.detail

    @pytest.mark.spec("DF-09-009")
    @pytest.mark.parametrize("docs", [True, False], ids=["empty", "absent"])
    def test_empty_target_set_fails(self, tmp_path: Path, docs: bool) -> None:
        _repo(tmp_path, {})
        if docs:
            (tmp_path / "docs").mkdir()

        with pytest.raises(MetadataLoadError, match="empty target set"):
            check_docs_frontmatter(tmp_path)


class TestUndeclared:
    """An undeclared page always fails; no baseline tolerates one (#3528)."""

    @pytest.mark.spec("DF-11-001")
    def test_undeclared_reader_facing_page_fails(self, tmp_path: Path) -> None:
        root = _repo(tmp_path, {"index.md": "# no frontmatter\n"})

        with pytest.raises(
            MetadataLoadErrors,
            match=r"add stakeholder_type, level \(DF-11-001\), page_type "
            r"\(DF-11-018\) and subject \(DF-11-025\)",
        ):
            check_docs_frontmatter(root)

    @pytest.mark.spec("DF-11-012")
    def test_undeclared_working_record_page_names_its_declaration(
        self, tmp_path: Path
    ) -> None:
        root = _repo(tmp_path, {"adr/0001-x.md": "# no frontmatter\n"})

        with pytest.raises(
            MetadataLoadErrors,
            match=r"add stakeholder_type: \[project-contributor\]",
        ):
            check_docs_frontmatter(root)


@pytest.mark.spec("DF-11-010")
class TestFragments:
    def test_whole_included_unnavved_file_is_a_fragment(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {
                "a/index.md": _READER
                + '{% include-markdown "../includes/note.md" %}\n',
                "b.md": _READER
                + '{% include-markdown "includes/note.md" %}\n',
                "includes/note.md": "Note.\n",
            },
            nav=["a/index.md", "b.md"],
        )

        tree = classify_docs_tree(root)

        assert tree.fragments == {"includes/note.md": ("a/index.md", "b.md")}
        assert "includes/note.md" not in tree.pages
        check_docs_frontmatter(root)

    def test_excluded_file_no_page_includes_is_neither(
        self, tmp_path: Path
    ) -> None:
        """An ``exclude_docs`` file is never built, so it has no reader."""
        root = _repo(
            tmp_path,
            {"a.md": _READER, "_gen/table.md": "| a |\n|---|\n| b |\n"},
            nav=["a.md"],
            exclude_docs="_gen/\n",
        )

        tree = classify_docs_tree(root)

        assert "_gen/table.md" not in tree.pages
        assert "_gen/table.md" not in tree.fragments
        check_docs_frontmatter(root)

    def test_excluded_file_a_page_includes_is_a_fragment(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {
                "a.md": _READER + '{% include-markdown "_gen/table.md" %}\n',
                "_gen/table.md": "| a |\n|---|\n| b |\n",
            },
            nav=["a.md"],
            exclude_docs="_gen/\n",
        )

        assert classify_docs_tree(root).fragments == {
            "_gen/table.md": ("a.md",)
        }

    def test_unprefixed_target_resolves_against_docs(
        self, tmp_path: Path
    ) -> None:
        """From a nested host, a target without ``./`` is still docs-relative."""
        root = _repo(
            tmp_path,
            {
                "a/b/page.md": _READER
                + '{% include-markdown "includes/note.md" %}\n',
                "includes/note.md": "Note.\n",
            },
            nav=["a/b/page.md"],
        )

        tree = classify_docs_tree(root)

        assert tree.fragments == {"includes/note.md": ("a/b/page.md",)}

    def test_glob_target_expands(self, tmp_path: Path) -> None:
        root = _repo(
            tmp_path,
            {
                "a/index.md": _READER
                + '{% include-markdown "../includes/*.md" %}\n',
                "includes/one.md": "One.\n",
                "includes/two.md": "Two.\n",
            },
            nav=["a/index.md"],
        )

        tree = classify_docs_tree(root)

        assert set(tree.fragments) == {"includes/one.md", "includes/two.md"}

    def test_fragment_declaring_a_key_is_reported(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {
                "index.md": _READER + '{% include-markdown "./_f.md" %}\n',
                "_f.md": "---\ntitle: F\nlevel: 100\n---\nF\n",
            },
            nav=["index.md"],
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        (failure,) = info.value.failures
        assert failure.location == "docs/_f.md:3"
        assert "must not declare level" in failure.detail
        assert "index.md" in failure.detail

    @pytest.mark.spec("DF-11-036")
    def test_fragment_declaring_a_page_type_is_reported(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {
                "index.md": _READER + '{% include-markdown "./_f.md" %}\n',
                "_f.md": "---\ntitle: F\npage_type: reference\n---\nF\n",
            },
            nav=["index.md"],
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        (failure,) = info.value.failures
        assert failure.location == "docs/_f.md:3"
        assert "must not declare page_type" in failure.detail

    @pytest.mark.spec("DF-11-026")
    def test_fragment_declaring_a_subject_is_reported(
        self, tmp_path: Path
    ) -> None:
        root = _repo(
            tmp_path,
            {
                "index.md": _READER + '{% include-markdown "./_f.md" %}\n',
                "_f.md": "---\ntitle: F\nsubject: protocol\n---\nF\n",
            },
            nav=["index.md"],
        )

        with pytest.raises(MetadataLoadErrors) as info:
            check_docs_frontmatter(root)

        (failure,) = info.value.failures
        assert failure.location == "docs/_f.md:3"
        assert "must not declare subject" in failure.detail

    def test_auto_appended_file_is_a_fragment(self, tmp_path: Path) -> None:
        root = _repo(
            tmp_path,
            {"index.md": _READER, "_acronyms/index.md": "*[CVD]: x\n"},
            auto_append=["docs/_acronyms/index.md"],
        )

        assert "_acronyms/index.md" in classify_docs_tree(root).fragments

    def test_marker_included_file_is_still_a_page(
        self, tmp_path: Path
    ) -> None:
        """A user story quoted on its traceability page keeps its own URL."""
        root = _repo(
            tmp_path,
            {
                "index.md": _READER
                + '{% include-markdown "./story.md" start="<!-- s -->" '
                'end="<!-- e -->" %}\n',
                "story.md": "# none\n",
            },
        )

        assert "story.md" in classify_docs_tree(root).pages

    def test_end_only_include_is_still_whole(self, tmp_path: Path) -> None:
        """Without ``start=`` the include copies from line 1, frontmatter too."""
        root = _repo(
            tmp_path,
            {
                "index.md": _READER
                + '{% include-markdown "./_f.md" end="<!-- e -->" %}\n',
                "_f.md": "Body.\n<!-- e -->\n",
            },
        )

        assert "_f.md" in classify_docs_tree(root).fragments

    def test_declaring_page_included_whole_is_reported(
        self, tmp_path: Path
    ) -> None:
        """Its frontmatter would render into the host (DF-11-004)."""
        root = _repo(
            tmp_path,
            {
                "host.md": _READER + '{% include-markdown "./page.md" %}\n',
                "page.md": _READER,
            },
            nav=["host.md", "page.md"],
        )

        with pytest.raises(MetadataLoadErrors, match="included whole by host"):
            check_docs_frontmatter(root)


# ---------------------------------------------------------------------------
# Entry points (AC-4) and the real tree
# ---------------------------------------------------------------------------


def test_cli_reports_failures_without_a_traceback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repo(tmp_path, {"index.md": "---\ntitle: a: b\n---\n"})
    monkeypatch.setattr(
        page_frontmatter_check, "_find_repo_root", lambda: root
    )

    with pytest.raises(SystemExit) as info:
        main([])

    assert info.value.code == 1
    err = capsys.readouterr().err
    assert err.startswith("[ERROR] 1 docs frontmatter finding(s)")
    assert "docs/index.md:2:9" in err


def test_cli_summarizes_a_passing_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repo(
        tmp_path,
        {"index.md": _READER, "adr/0001-x.md": _RECORD},
        nav=["index.md"],
    )
    monkeypatch.setattr(
        page_frontmatter_check, "_find_repo_root", lambda: root
    )

    main([])

    assert capsys.readouterr().out == (
        "Checked 1 reader-facing and 1 working-record page(s); "
        "0 include fragment(s) excluded.\n"
    )


def test_committed_tree_passes() -> None:
    """Every committed page declares; nothing is tolerated undeclared."""
    check_docs_frontmatter()


@pytest.mark.parametrize(
    "changed",
    [
        "docs/tutorials/deep/page.md",
        "mkdocs.yml",
        "vultron/metadata/docs/page_schema/frontmatter.py",
        "vultron/metadata/base.py",
        "vultron/metadata/file_loading.py",
    ],
)
def test_pre_commit_hook_runs_on_every_input(changed: str) -> None:
    config = yaml.safe_load(
        (repo_root() / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    )
    hooks = {
        hook["id"]: hook
        for repo in config["repos"]
        for hook in repo.get("hooks", [])
    }
    hook = hooks["validate-docs-page-frontmatter"]

    assert "vultron.metadata.docs.page_frontmatter" in hook["entry"]
    assert hook["pass_filenames"] is False
    assert re.search(hook["files"], changed)


@pytest.mark.spec("DF-11-001")
def test_the_committed_docs_tree_passes() -> None:
    """The gate CI enforces, independent of whether the hook ran locally."""
    result = check_docs_frontmatter()

    assert result.reader_pages > 0
    assert result.working_record_pages > 0


def _start(thread: str) -> str:
    """A reader-facing start page declaring the YAML *thread*."""
    return _READER.replace("---\n# T", f"thread:\n{thread}---\n# T", 1)


_THREAD = "  - title: Go\n    kind: set\n    members:\n      - page: a.md\n        blurb: b.\n"


@pytest.mark.spec("DF-11-013")
class TestThreadKey:
    def test_a_start_page_thread_passes(self, tmp_path: Path) -> None:
        root = _repo(
            tmp_path, {"start/s.md": _start(_THREAD), "a.md": _READER}
        )
        assert check_docs_frontmatter(root).reader_pages == 2

    def test_a_malformed_thread_is_a_finding_at_its_line(
        self, tmp_path: Path
    ) -> None:
        bad = _THREAD.replace("        blurb: b.\n", "")
        root = _repo(tmp_path, {"start/s.md": _start(bad), "a.md": _READER})
        with pytest.raises(MetadataLoadErrors) as exc:
            check_docs_frontmatter(root)
        (failure,) = exc.value.failures
        assert "blurb" in str(failure)
        assert str(failure).startswith("docs/start/s.md:7 ")

    @pytest.mark.parametrize("rel", ["start/index.md", "topics/x.md"])
    def test_a_thread_off_a_start_page_is_a_finding(
        self, tmp_path: Path, rel: str
    ) -> None:
        root = _repo(tmp_path, {rel: _start(_THREAD), "a.md": _READER})
        with pytest.raises(MetadataLoadErrors, match="not a start page"):
            check_docs_frontmatter(root)
