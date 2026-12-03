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
"""Pins ``deciding-and-queuing.md``, the one rule for what agents queue (PAD-21).

Each requirement of PAD-21 is written in one shared document; these tests check
that the document carries each rule, and that the documents which used to hold
parts of it point to it instead.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[2]
SHARED = REPO_ROOT / ".agents" / "skills" / "shared"
DOC = SHARED / "deciding-and-queuing.md"
DOC_NAME = DOC.name


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """The body of the ``##`` section whose heading starts with *heading*."""
    match = re.search(
        rf"^## {re.escape(heading)}.*?$(.*?)(?=^## |\Z)", text, re.M | re.S
    )
    assert match, f"no `## {heading}` section"
    return match.group(1)


@pytest.mark.parametrize(
    "heading",
    [
        pytest.param(
            "1. Intent belongs to the maintainer",
            marks=pytest.mark.spec("PAD-21-001"),
            id="PAD-21-001",
        ),
        pytest.param(
            "2. The queue test",
            marks=pytest.mark.spec("PAD-21-002"),
            id="PAD-21-002",
        ),
        pytest.param(
            "3. Ask one level up",
            marks=pytest.mark.spec("PAD-21-004"),
            id="PAD-21-004",
        ),
        pytest.param(
            "4. A rule the case contradicts",
            marks=pytest.mark.spec("PAD-21-005"),
            id="PAD-21-005",
        ),
        pytest.param(
            "5. An emerging rule",
            marks=pytest.mark.spec("PAD-21-006"),
            id="PAD-21-006",
        ),
        pytest.param(
            "6. Keep working",
            marks=pytest.mark.spec("PAD-21-007"),
            id="PAD-21-007",
        ),
        pytest.param(
            "7. What holds a PR",
            marks=pytest.mark.spec("PAD-21-008"),
            id="PAD-21-008",
        ),
        pytest.param(
            "8. Past answers carry their reasons",
            marks=pytest.mark.spec("PAD-21-010"),
            id="PAD-21-010",
        ),
        pytest.param(
            "9. Relays filter first",
            marks=pytest.mark.spec("PAD-21-012"),
            id="PAD-21-012",
        ),
    ],
)
def test_the_document_has_a_section_per_rule(heading):
    assert _section(_text(DOC), heading).strip()


@pytest.mark.spec("PAD-21-002", "PAD-21-003")
class TestQueueTest:
    """§ 2 names both halves, the four kinds and the exclusions."""

    @pytest.fixture
    def section(self) -> str:
        return _section(_text(DOC), "2. The queue test")

    @pytest.mark.parametrize(
        "kind",
        [
            "acceptance criteria",
            "two rules that disagree",
            "ambiguous rule wording",
            "spec, note or ADR",
        ],
    )
    def test_each_kind_is_named(self, section, kind):
        assert kind in section

    @pytest.mark.parametrize(
        "exclusion",
        [
            "exactly what the issue asked",
            "following a rule that fits",
            "a step a rule requires",
            "easy to undo",
            "Uncertainty alone does not queue",
        ],
    )
    def test_each_exclusion_is_named(self, section, exclusion):
        assert exclusion in section


@pytest.mark.spec("PAD-21-009")
def test_a_rule_mandated_ask_is_a_queued_item_that_holds_its_pr():
    section = _section(_text(DOC), "7. What holds a PR")
    assert "ADR-0120" in section
    assert "holds its PR" in section


@pytest.mark.spec("PAD-21-010")
def test_the_standing_answer_quotes_and_links_the_maintainer():
    section = _section(_text(DOC), "8. Past answers carry their reasons")
    row = next(ln for ln in section.splitlines() if "ADR-0120" in ln)
    assert '"update ADRs in place where appropriate is approved"' in row
    assert "https://github.com/CERTCC/Vultron/issues/" in row


@pytest.mark.spec("PAD-21-013")
@pytest.mark.parametrize(
    "path",
    [
        SHARED / "asking-the-user.md",
        SHARED / "completeness-doctrine.md",
        SHARED / "pr-body-guide.md",
        REPO_ROOT / "notes" / "agentic-workflow.md",
    ],
    ids=lambda p: p.name,
)
def test_the_documents_that_held_parts_of_the_rule_point_to_it(path):
    assert DOC_NAME in _text(path)


@pytest.mark.spec("PAD-21-013")
def test_agents_md_skill_interaction_rules_points_to_it():
    section = _section(
        _text(REPO_ROOT / "AGENTS.md"), "Skill Interaction Rules"
    )
    assert DOC_NAME in section


@pytest.mark.spec("PAD-21-005")
def test_gate_2_follows_the_contradicted_rule_handling():
    doctrine = _text(SHARED / "completeness-doctrine.md")
    match = re.search(r"^### Gate 2.*?(?=^## )", doctrine, re.M | re.S)
    assert match, "no Gate 2 section"
    gate2 = match.group(0)
    assert f"`{DOC_NAME}` § 4" in gate2
    assert "holds in draft" in gate2


@pytest.mark.spec("PAD-21-011")
def test_both_pr_templates_carry_the_decisions_section():
    guide = _text(SHARED / "pr-body-guide.md")
    assert guide.count("\n## Decisions I made\n") == 2
    assert "**Queued:**" in guide
    create_pr = _text(
        REPO_ROOT / ".agents" / "skills" / "create-pr" / "SKILL.md"
    )
    assert create_pr.count("\n## Decisions I made\n") == 2
