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
"""The shared Dockerfile reader parses stages as Docker does."""

from __future__ import annotations

from test.ci._dockerfile import instructions, lineage, stages


def test_a_comment_or_blank_line_inside_a_continuation_is_dropped() -> None:
    text = "RUN echo a \\\n# uv sync in a comment\n\n    && echo b\nCMD x\n"
    assert instructions(text) == ["RUN echo a  && echo b", "CMD x"]


def test_stage_names_are_case_insensitive() -> None:
    parsed = stages("FROM python AS Base\nFROM BASE AS Dev\nRUN x\n")
    assert lineage(parsed, "dev") == ["dev", "base"]
    assert parsed["dev"] == ("base", ["RUN x"])


def test_a_stage_named_for_its_parent_is_listed_once() -> None:
    assert lineage(stages("FROM python AS python\n"), "python") == ["python"]


def test_an_unnamed_stage_keeps_its_index_and_its_parent() -> None:
    parsed = stages("FROM python AS base\nRUN a\nFROM base\nRUN b\n")
    assert parsed["base"] == ("python", ["RUN a"])
    assert parsed["1"] == ("base", ["RUN b"])
