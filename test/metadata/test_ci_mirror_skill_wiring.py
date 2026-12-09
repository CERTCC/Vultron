"""The push gates call the CI mirror before they push.

PAD-18-021: `create-pr` runs `prepush-ci-mirror` before its first push, and
`pr-execute` before each push. A skill is prose, so these tests pin where the
command sits relative to the push step.
"""

from __future__ import annotations

from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parents[2] / ".agents" / "skills"


def _text(skill: str) -> str:
    return (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")


def _section(text: str, start: str, end: str) -> str:
    begin = text.index(start)
    return text[begin : text.index(end, begin)]


@pytest.mark.spec("PAD-18-021")
def test_create_pr_runs_the_mirror_before_its_push() -> None:
    text = _text("create-pr")
    mirror = _section(text, "### 3c — CI mirror", "## Phase 4")

    assert "uv run prepush-ci-mirror" in mirror
    assert "printf '\\nexit: %s\\n' \"$rc\"" in mirror
    assert text.index("### 3c — CI mirror") < text.index(
        "git push -u origin HEAD"
    )
    assert "Never push past a failing Phase 3c mirror" in text


@pytest.mark.spec("PAD-18-021")
def test_pr_execute_runs_the_mirror_before_each_push() -> None:
    text = _text("pr-execute")
    gate = _section(
        text, "#### Step 3 — Run the local gate", "#### Step 4 — Push"
    )

    assert "uv run prepush-ci-mirror --base <base_ref> --pr <number>" in gate
    assert "printf '\\nexit: %s\\n' \"$rc\"" in gate


@pytest.mark.spec("PAD-18-021")
@pytest.mark.parametrize(
    ("skill", "base"), [("create-pr", "main"), ("pr-execute", "<base_ref>")]
)
def test_the_type_checker_shares_the_mirrors_memo(
    skill: str, base: str
) -> None:
    # The mirror runs pyright-changed through run-if-changed.sh under the key
    # `pyright-changed-{base}`; a bare run just before it would leave no
    # record and type-check the files twice, and a key without the base would
    # let a pass against one base skip the run against another. A
    # whole-project pyright run is neither one's business (PAD-18-027).
    text = _text(skill)

    assert "uv run ruff check && uv run pyright-changed" not in text
    assert (
        f'"$G" pyright-changed-{base} vultron/ test/ pyrightconfig.json '
        "uv.lock -- uv run pyright-changed"
    ) in text
