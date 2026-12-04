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
"""Read the OASIS stage of the upstream draft (CSAF-05-005).

The stage is the first ``##`` heading after the ``#`` title of the front
matter, such as ``## Committee Specification Draft 04``. It is mapped to the
abbreviation the pin record's ``draft_stage`` uses, such as ``CSD04``. A
heading the mapping does not know is a problem to report, never a guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

#: The front matter of the CSAF 2.1 draft, in the upstream repository.
FRONTMATTER_FILE = PurePosixPath("csaf_2.1/prose/edit/src/frontmatter.md")


#: Each stage heading the mapping knows, matched in full, and the prefix of
#: the abbreviation it maps to.
_STAGES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"Committee Specification Draft (\d{2})"), "CSD"),
    (re.compile(r"Committee Specification (\d{2})"), "CS"),
)


#: A Markdown heading line of any level; ``#tag`` with no space is not one.
_HEADING = re.compile(r"#{1,6}(\s|$)")


class UnknownStageError(ValueError):
    """The front matter names no stage the mapping knows."""


@dataclass(frozen=True)
class StageChange:
    """The pinned stage and a different stage upstream names."""

    pinned: str
    upstream: str
    heading: str


def _stage_heading(text: str) -> str:
    """Return the text of the first ``##`` heading after the ``#`` title."""
    lines = iter(text.splitlines())
    for line in lines:
        if line.startswith("# "):
            break
    else:
        raise UnknownStageError("it has no `#` title")
    for line in lines:
        if line.startswith("## "):
            return line[3:].strip()
        if _HEADING.match(line):
            break
    raise UnknownStageError("it has no `##` stage heading after the title")


def stage_of(text: str) -> tuple[str, str]:
    """Return the stage abbreviation the front matter *text* names, and its heading.

    Raises:
        UnknownStageError: there is no stage heading, or the mapping does not
            know it.
    """
    heading = _stage_heading(text)
    for pattern, prefix in _STAGES:
        match = pattern.fullmatch(heading)
        if match is not None:
            return f"{prefix}{match.group(1)}", heading
    raise UnknownStageError(
        f"its stage heading `## {heading}` is not one the watch can map"
    )


def compare_stage(
    pinned_stage: str, upstream: Path
) -> tuple[StageChange | None, str]:
    """Return the stage change upstream, if any, and a problem when it cannot be read.

    A front matter upstream that is gone, not UTF-8 or names no stage the
    mapping knows is a problem to report.
    """
    path = upstream / FRONTMATTER_FILE
    if not path.is_file():
        return None, f"`{FRONTMATTER_FILE}` is gone upstream"
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None, f"`{FRONTMATTER_FILE}` is not UTF-8 upstream"
    try:
        stage, heading = stage_of(text)
    except UnknownStageError as exc:
        return (
            None,
            f"`{FRONTMATTER_FILE}` names no stage the pin can follow: {exc}; "
            "add the heading to `_STAGES` in "
            "`vultron/metadata/csaf/draft_watch/stage.py`",
        )
    if stage == pinned_stage:
        return None, ""
    return StageChange(
        pinned=pinned_stage, upstream=stage, heading=heading
    ), ""
