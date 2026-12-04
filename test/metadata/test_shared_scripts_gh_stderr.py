"""No ``.agents/skills/shared/`` script parses gh's stderr (#6847).

gh prints notices on stderr — since 2.105.0 a ``hint:`` block for every
``gh pr view`` of an open PR. A capture or pipe that merges stderr into
stdout (``2>&1``, ``|&``) hands that notice to whatever parses the output,
so a script keeps gh's stderr apart and shows it only when gh fails.

The check reads the scripts as text and needs no ``jq``, so it lives apart
from the script-running tests that skip without it.
"""

from __future__ import annotations

import re

import pytest

from test.metadata._script_sandbox import SHARED

_GH = re.compile(r"(?<![\w./-])gh\s")
_MERGE = re.compile(r"2>&1|\|&")
# Discarding both streams parses nothing, so it is not a merge.
_DISCARD = re.compile(r">\s*/dev/null\s+2>&1|&>\s*/dev/null")
# A gh pipeline that merges stderr into the pipe, continuation lines included.
_PIPE = re.compile(
    r"(?<![\w./-])gh\s(?:[^;\n|]|\\\n)*?(?:2>&1(?:[^;\n|]|\\\n)*\||\|&)"
)
_COMMENT = re.compile(r"(?:^|(?<=\s))#.*$", re.MULTILINE)


def _substitutions(text: str) -> list[tuple[int, str]]:
    """Every ``$(…)`` and backtick span of *text*, with its start offset."""
    spans: list[tuple[int, str]] = []
    for start in [m.start() for m in re.finditer(r"\$\(", text)]:
        depth, i = 0, start + 1
        while i < len(text):
            if text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        spans.append((start, text[start : i + 1]))
    spans.extend((m.start(), m.group()) for m in re.finditer(r"`[^`]*`", text))
    return spans


def gh_stderr_merges(script: str) -> list[int]:
    """Lines of *script* where gh's stderr reaches parsed output."""
    text = _DISCARD.sub("", _COMMENT.sub("", script))
    starts = {
        offset
        for offset, span in _substitutions(text)
        if _GH.search(span) and _MERGE.search(span)
    }
    starts |= {m.start() for m in _PIPE.finditer(text)}
    return sorted(text.count("\n", 0, offset) + 1 for offset in starts)


@pytest.mark.parametrize(
    "script",
    [
        pytest.param("X=$(gh pr view 7 --json a 2>&1)\n", id="one-line"),
        pytest.param(
            'X=$(gh api graphql -f query="{\n  a\n}" 2>&1)\n', id="multi-line"
        ),
        pytest.param(
            "X=$(gh pr view 7 \\\n  --json a 2>&1)\n", id="continuation"
        ),
        pytest.param("gh pr view 7 --json a 2>&1 | jq .a\n", id="pipe"),
        pytest.param("gh pr view 7 --json a |& jq .a\n", id="pipe-amp"),
        pytest.param("X=`gh pr view 7 2>&1`\n", id="backticks"),
    ],
)
def test_a_merged_gh_stderr_is_found(script: str) -> None:
    assert gh_stderr_merges(script) == [1]


@pytest.mark.parametrize(
    "script",
    [
        pytest.param('X=$(gh pr view 7 2>"$GH_ERR")\n', id="kept-apart"),
        pytest.param("X=$(gh pr view 7 2>/dev/null)\n", id="discarded"),
        pytest.param(
            "if gh issue view 7 >/dev/null 2>&1; then :; fi\n",
            id="both-discarded",
        ),
        pytest.param(
            "OUT=$(git push 2>&1)  # retry through the proxy\n",
            id="not-gh",
        ),
        pytest.param("# X=$(gh pr view 7 2>&1)\n", id="comment"),
    ],
)
def test_a_kept_apart_gh_stderr_is_not_found(script: str) -> None:
    assert gh_stderr_merges(script) == []


def test_no_shared_script_parses_gh_stderr() -> None:
    """AC-3: every gh output a shared script parses is stdout alone."""
    scripts = sorted(SHARED.glob("*.sh"))
    names = {path.name for path in scripts}
    # A moved directory would scan nothing and pass.
    assert {"merge-state.sh", "wait-for-ci.sh"} <= names
    violations = [
        f"{path.name}:{line}"
        for path in scripts
        for line in gh_stderr_merges(path.read_text(encoding="utf-8"))
    ]
    assert not violations, (
        "these merge gh's stderr into output they parse; capture it with "
        f'2>"$GH_ERR" and show it only on failure: {", ".join(violations)}'
    )
