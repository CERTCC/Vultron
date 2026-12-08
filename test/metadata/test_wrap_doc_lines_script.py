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
"""Tests for ``scripts/wrap_doc_lines.py``, the W505 hard-ceiling wrap.

Each test writes a module to a temporary tree and runs the script's ruff pass
over it, so the lines it splits are the lines ruff's ``W505`` reports at
:data:`~vultron.metadata.line_length.DOC_LINE_CEILING`.

Specs: PD-10-002, PD-10-007.
"""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from test.metadata._line_text import words
from vultron.metadata.line_length import (
    DOC_LINE_CEILING,
    LINE_LIMIT,
    is_overlong,
)

_SCRIPTS = Path(__file__).parents[2] / "scripts"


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


wrap = _load("wrap_doc_lines")


#: Text that runs past the ceiling after any prefix the tests give it.
_LONG = words(DOC_LINE_CEILING + 10)


def _run(tmp_path: Path, source: str) -> tuple[str, list[str]]:
    """Wrap ``m.py`` holding *source*; return its new text and the reports."""
    path = tmp_path / "m.py"
    path.write_text(source, encoding="utf-8")
    reports = wrap.wrap_tree(tmp_path)
    return path.read_text(encoding="utf-8"), [str(r) for r in reports]


@pytest.fixture(autouse=True)
def _fixed_ruff_config(tmp_path: Path) -> None:
    """A ``ruff.toml`` in the tree, so no config above *tmp_path* is read.

    The script runs ruff with the tree's own configuration; without one of its
    own the tree would pick up whatever ruff config the user or a parent
    directory holds.
    """
    (tmp_path / "ruff.toml").write_text("[lint]\n", encoding="utf-8")


def _lines_fit(text: str) -> None:
    """No line of *text* is over the added-line limit."""
    assert not [ln for ln in text.splitlines() if is_overlong(ln)]


@pytest.mark.spec("PD-10-007")
class TestComments:
    def test_a_comment_is_split_keeping_its_indent_and_marker(
        self, tmp_path: Path
    ) -> None:
        text, reports = _run(tmp_path, f"def f():\n    #: {_LONG}\n    pass\n")
        assert reports == []
        body = text.splitlines()[1:-1]
        assert len(body) == 2
        assert all(ln.startswith("    #: ") for ln in body)
        assert " ".join(ln.removeprefix("    #: ") for ln in body) == _LONG
        _lines_fit(text)

    def test_a_list_item_gets_a_hanging_indent(self, tmp_path: Path) -> None:
        text, _ = _run(tmp_path, f"# - {_LONG}\n")
        assert text.splitlines()[1].startswith("#   word")

    def test_a_comment_with_a_pragma_is_reported_and_kept(
        self, tmp_path: Path
    ) -> None:
        source = f"# {_LONG}  # type: ignore\n"
        text, reports = _run(tmp_path, source)
        assert text == source
        assert reports == ["m.py:1: not wrapped (a pragma)"]

    def test_a_hash_in_a_url_fragment_is_not_a_pragma(
        self, tmp_path: Path
    ) -> None:
        text, reports = _run(
            tmp_path, f"# see https://example.org/page#a-slug {_LONG}\n"
        )
        assert reports == []
        _lines_fit(text)

    def test_the_rest_of_the_sentence_is_pulled_up(
        self, tmp_path: Path
    ) -> None:
        source = f"# {_LONG}\n# ends here.\n# Next sentence stays.\nx = 1\n"
        text, _ = _run(tmp_path, source)
        lines = text.splitlines()
        assert lines[1].endswith("ends here.")
        assert lines[2] == "# Next sentence stays."
        _lines_fit(text)

    def test_a_list_item_below_is_not_pulled_up(self, tmp_path: Path) -> None:
        source = f"# {_LONG}\n# - item\n"
        text, _ = _run(tmp_path, source)
        assert text.splitlines()[-1] == "# - item"

    @pytest.mark.parametrize(
        "below", ["#     result = compute(a, b)", "#    deeper indent"]
    )
    def test_code_or_other_spacing_below_is_not_pulled_up(
        self, tmp_path: Path, below: str
    ) -> None:
        source = f"# {_LONG} and\n{below}\n"
        text, _ = _run(tmp_path, source)
        assert text.splitlines()[-1] == below

    def test_a_trailing_comment_on_code_is_left_alone(
        self, tmp_path: Path
    ) -> None:
        source = f"x = 1  # {_LONG}\n"
        assert _run(tmp_path, source) == (source, [])


@pytest.mark.spec("PD-10-007")
class TestDocstrings:
    def test_the_opening_line_keeps_its_quotes(self, tmp_path: Path) -> None:
        source = f'def f():\n    """{_LONG}."""\n'
        text, reports = _run(tmp_path, source)
        assert reports == []
        lines = text.splitlines()
        assert lines[1].startswith('    """word')
        assert lines[-1].startswith("    word")
        assert lines[-1].endswith('."""')
        _lines_fit(text)
        tree = ast.parse(text)
        func = tree.body[0]
        assert isinstance(func, ast.FunctionDef)
        assert ast.get_docstring(func) is not None

    def test_a_body_line_keeps_its_indent(self, tmp_path: Path) -> None:
        source = f'def f():\n    """Summary.\n\n    {_LONG}\n    """\n'
        text, _ = _run(tmp_path, source)
        first, second = text.splitlines()[3:5]
        assert first.startswith("    word")
        assert second.startswith("    word")
        _lines_fit(text)

    def test_the_rest_of_the_sentence_is_pulled_up(
        self, tmp_path: Path
    ) -> None:
        source = f'"""Summary.\n\n{_LONG}\nends here.\nNext stays.\n"""\n'
        text, _ = _run(tmp_path, source)
        lines = text.splitlines()
        assert lines[3].endswith("ends here.")
        assert lines[4] == "Next stays."
        _lines_fit(text)

    @pytest.mark.parametrize(
        "below",
        [
            "- item",
            ".. note::",
            ":param x: y",
            "    deeper",
            "```python",
            "~~~",
            "=====",
            "| a | b |",
            "+---+---+",
        ],
    )
    def test_a_line_that_is_not_plain_prose_is_not_pulled_up(
        self, tmp_path: Path, below: str
    ) -> None:
        source = f'"""Summary.\n\n{_LONG}\n{below}\n"""\n'
        text, _ = _run(tmp_path, source)
        assert below in text.splitlines()

    def test_two_reported_lines_in_one_sentence_wrap_once(
        self, tmp_path: Path
    ) -> None:
        source = f'"""Summary.\n\n{_LONG}\n{_LONG}.\n"""\n'
        text, reports = _run(tmp_path, source)
        assert reports == []
        assert " ".join(text.splitlines()[2:-1]) == f"{_LONG} {_LONG}."
        _lines_fit(text)

    def test_a_section_entry_gets_a_hanging_indent(
        self, tmp_path: Path
    ) -> None:
        source = f'def f(x):\n    """Do.\n\n    Args:\n        x: {_LONG}\n    """\n'
        text, _ = _run(tmp_path, source)
        assert text.splitlines()[5].startswith(" " * 12 + "word")

    @pytest.mark.parametrize(
        ("head", "hang"), [(":param x: ", 4), (".. note:: ", 3)]
    )
    def test_a_field_or_directive_gets_a_hanging_indent(
        self, tmp_path: Path, head: str, hang: int
    ) -> None:
        source = f'"""Summary.\n\n{head}{_LONG}\n"""\n'
        text, _ = _run(tmp_path, source)
        assert text.splitlines()[3].startswith(" " * hang + "word")

    def test_a_colon_line_outside_a_section_gets_no_extra_indent(
        self, tmp_path: Path
    ) -> None:
        source = f'"""Summary.\n\nNote: {_LONG}\n"""\n'
        text, _ = _run(tmp_path, source)
        assert text.splitlines()[3].startswith("word")

    def test_an_unbreakable_token_goes_on_its_own_line(
        self, tmp_path: Path
    ) -> None:
        token = "``" + "a" * (LINE_LIMIT + 20) + "``"
        text, reports = _run(tmp_path, f'"""Summary.\n\nSee {token}.\n"""\n')
        assert reports == []
        assert f"{token}." in text.splitlines()
        _lines_fit(text)

    def test_a_literal_block_line_is_reported_and_kept(
        self, tmp_path: Path
    ) -> None:
        source = f'"""Run::\n\n    {_LONG}\n"""\n'
        text, reports = _run(tmp_path, source)
        assert text == source
        assert reports == ["m.py:3: not wrapped (a code sample)"]

    def test_a_fenced_line_is_reported_and_kept(self, tmp_path: Path) -> None:
        source = f'"""Run.\n\n```bash\n{_LONG}\n```\n"""\n'
        assert _run(tmp_path, source)[1] == [
            "m.py:4: not wrapped (a code sample)"
        ]

    def test_inline_triple_backticks_open_no_fence(
        self, tmp_path: Path
    ) -> None:
        source = f'"""Run.\n\n``` `x` ```.\n{_LONG}\n"""\n'
        assert _run(tmp_path, source)[1] == []

    def test_a_tilde_fenced_line_is_reported_and_kept(
        self, tmp_path: Path
    ) -> None:
        source = f'"""Run.\n\n~~~\n```\n{_LONG}\n~~~\n"""\n'
        text, reports = _run(tmp_path, source)
        assert text == source
        assert reports == ["m.py:5: not wrapped (a code sample)"]

    @pytest.mark.parametrize("header", ["Example:", "Examples:"])
    def test_an_example_section_line_is_reported(
        self, tmp_path: Path, header: str
    ) -> None:
        source = f'"""Run.\n\n{header}\n    {_LONG}\n"""\n'
        assert _run(tmp_path, source)[1] == [
            "m.py:4: not wrapped (a code sample)"
        ]

    def test_doctest_output_is_reported(self, tmp_path: Path) -> None:
        source = f'"""Run.\n\n>>> f()\n{_LONG}\n"""\n'
        assert _run(tmp_path, source)[1] == [
            "m.py:4: not wrapped (a code sample)"
        ]

    def test_a_nested_literal_block_line_is_reported(
        self, tmp_path: Path
    ) -> None:
        source = f'"""Run::\n\n    if x:\n        {_LONG}\n"""\n'
        assert _run(tmp_path, source)[1] == [
            "m.py:4: not wrapped (a code sample)"
        ]

    def test_a_code_block_directive_line_is_reported(
        self, tmp_path: Path
    ) -> None:
        source = f'"""Run.\n\n.. code-block:: bash\n\n    {_LONG}\n"""\n'
        assert _run(tmp_path, source)[1] == [
            "m.py:5: not wrapped (a code sample)"
        ]

    def test_prose_after_a_literal_block_is_wrapped(
        self, tmp_path: Path
    ) -> None:
        source = f'"""Run::\n\n    code\n\n{_LONG}\n"""\n'
        text, reports = _run(tmp_path, source)
        assert reports == []
        _lines_fit(text)

    def test_a_doctest_line_is_reported(self, tmp_path: Path) -> None:
        source = f'"""Run.\n\n>>> {_LONG}\n"""\n'
        assert _run(tmp_path, source)[1] == [
            "m.py:3: not wrapped (a code sample)"
        ]

    @pytest.mark.parametrize("gap", ["   ", "  │  "])
    def test_aligned_text_is_reported_and_kept(
        self, tmp_path: Path, gap: str
    ) -> None:
        source = f'"""Table.\n\n- ``a``{gap}{_LONG}\n"""\n'
        text, reports = _run(tmp_path, source)
        assert text == source
        assert reports == ["m.py:3: not wrapped (aligned text)"]


@pytest.mark.spec("PD-10-007")
class TestGuards:
    """Branches ruff's own output does not reach, called directly."""

    def test_a_split_ending_in_a_backslash_is_refused(self) -> None:
        text = words(LINE_LIMIT - 4) + " \\ " + words(40)
        with pytest.raises(wrap.Unwrappable, match="backslash"):
            wrap.wrap_comment([f"# {text}"], 0)

    def test_a_docstring_opened_mid_line_is_refused(self) -> None:
        line = f'x = 1; """{_LONG}"""'
        with pytest.raises(wrap.Unwrappable, match="mid-line"):
            wrap._wrap_row([line + "\n"], [(1, 1)], 1)

    def test_a_code_line_is_refused(self) -> None:
        with pytest.raises(wrap.Unwrappable, match="neither"):
            wrap._wrap_row([f"x = {_LONG!r}\n"], [], 1)

    def test_a_line_without_a_marker_is_refused_as_a_comment(self) -> None:
        with pytest.raises(wrap.Unwrappable, match="not a comment line"):
            wrap.wrap_comment([_LONG], 0)

    def test_a_reported_row_is_kept_by_wrap_file(self, tmp_path: Path) -> None:
        path = tmp_path / "m.py"
        source = f"x = {_LONG!r}\n"
        path.write_text(source, encoding="utf-8")
        reports = wrap.wrap_file(path, "m.py", [1])
        assert [str(r) for r in reports] == [
            "m.py:1: not wrapped (a string opened mid-line)"
        ]
        assert path.read_text(encoding="utf-8") == source


@pytest.mark.spec("PD-10-007")
class TestTree:
    def test_a_line_under_the_ceiling_is_left_alone(
        self, tmp_path: Path
    ) -> None:
        source = f"# {words(DOC_LINE_CEILING - 2)}\n"
        assert _run(tmp_path, source) == (source, [])

    def test_several_rows_in_one_file_are_each_wrapped(
        self, tmp_path: Path
    ) -> None:
        source = f"# {_LONG}.\nx = 1\n# {_LONG}.\ny = 2\n# {_LONG}.\n"
        text, reports = _run(tmp_path, source)
        assert reports == []
        lines = text.splitlines()
        assert lines.count("x = 1") == 1
        assert lines.count("y = 2") == 1
        assert lines.index("y = 2") - lines.index("x = 1") == 3
        assert sum(ln.endswith(".") for ln in lines if ln.startswith("#")) == 3
        _lines_fit(text)

    def test_a_row_after_a_wrap_is_reported_at_its_own_row(
        self, tmp_path: Path
    ) -> None:
        source = f"# {_LONG}.\n# {_LONG}.\n# {_LONG}  # type: x\n"
        _, reports = _run(tmp_path, source)
        assert reports == ["m.py:3: not wrapped (a pragma)"]

    def test_crlf_line_endings_are_kept(self, tmp_path: Path) -> None:
        path = tmp_path / "m.py"
        path.write_bytes(f"x = 1\r\n# {_LONG}.\r\ny = 2\r\n".encode())
        assert wrap.wrap_tree(tmp_path) == []
        data = path.read_bytes()
        assert data.count(b"\r\n") == data.count(b"\n") == 4

    def test_a_second_run_changes_nothing(self, tmp_path: Path) -> None:
        source = f'"""{_LONG}\n\n{_LONG}\n"""\n\n# {_LONG}\nx = 1\n'
        once, _ = _run(tmp_path, source)
        assert once != source
        assert _run(tmp_path, once) == (once, [])

    def test_a_noqa_line_is_left_alone(self, tmp_path: Path) -> None:
        source = f"# {_LONG}  # noqa: W505\n"
        assert _run(tmp_path, source) == (source, [])

    def test_source_ruff_cannot_parse_raises(self, tmp_path: Path) -> None:
        (tmp_path / "m.py").write_text("def (:\n", encoding="utf-8")
        with pytest.raises(SyntaxError, match=r"m\.py"):
            wrap.wrap_tree(tmp_path)

    def test_main_exits_1_when_a_line_is_left(self, tmp_path: Path) -> None:
        (tmp_path / "m.py").write_text(
            f'"""Run::\n\n    {_LONG}\n"""\n', encoding="utf-8"
        )
        assert wrap.main(["--repo-root", str(tmp_path)]) == 1

    def test_main_exits_0_on_a_clean_tree(self, tmp_path: Path) -> None:
        (tmp_path / "m.py").write_text("x = 1\n", encoding="utf-8")
        assert wrap.main(["--repo-root", str(tmp_path)]) == 0
