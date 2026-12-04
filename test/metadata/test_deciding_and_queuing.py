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

from test.metadata._agent_docs import skill_steps

REPO_ROOT = Path(__file__).parents[2]
SHARED = REPO_ROOT / ".agents" / "skills" / "shared"
DOC = SHARED / "deciding-and-queuing.md"
DOC_NAME = DOC.name


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str, level: str = "##") -> str:
    """The body of the *level* section whose heading starts with *heading*.

    The section ends at the next heading of exactly the same level, so a
    higher-level heading does not end it (a ``# comment`` line in a code
    block would). Whitespace is collapsed, so a phrase matches across a line
    wrap.
    """
    match = re.search(
        rf"^{level} {re.escape(heading)}.*?$(.*?)(?=^{level} |\Z)",
        text,
        re.M | re.S,
    )
    assert match, f"no `{level} {heading}` section"
    return " ".join(match.group(1).split())


#: Per rule: its section of the shared document, and the phrases that state
#: the rule there, so a rewrite that drops or inverts the rule fails.
_RULE_SECTIONS = [
    (
        "PAD-21-001",
        "1. Intent belongs to the maintainer",
        ["Decide means yourself", 'under "Decisions I made"'],
    ),
    (
        "PAD-21-004",
        "3. Ask one level up",
        ["climb to the intent question underneath it and queue that one"],
    ),
    (
        "PAD-21-005",
        "4. A rule the case contradicts",
        [
            "do not write a one-off exception",
            "build on the rewrite, and queue the rewrite",
            "An inverted premise is the same event",
        ],
    ),
    (
        "PAD-21-006",
        "5. An emerging rule",
        ["The work depends on it:", "record it as a learning for `learn`"],
    ),
    (
        "PAD-21-007",
        "6. Keep working",
        [
            'Stop and wait for an answer only when a "no" would throw away '
            "most of your work",
            "build your choice, queue the item, and keep going",
        ],
    ),
    (
        "PAD-21-008",
        "7. What holds a PR",
        [
            "hold their PR in draft until the maintainer answers",
            "a change to a spec, note or ADR",
            "a choice between two rules that disagree",
            "Every other queued item merges normally",
            "`**Queued, holds this PR:**`",
        ],
    ),
    (
        "PAD-21-010",
        "8. Past answers carry their reasons",
        [
            "quotes their words or links to them",
            "A paraphrase does not count",
            "applied your reason",
        ],
    ),
    (
        "PAD-21-012",
        "9. Relays filter first",
        ["answer it yourself", "rewrite it one level up (§ 3) and queue it"],
    ),
]


@pytest.mark.parametrize(
    ("heading", "phrases"),
    [
        pytest.param(
            heading, phrases, marks=pytest.mark.spec(spec_id), id=spec_id
        )
        for spec_id, heading, phrases in _RULE_SECTIONS
    ],
)
def test_each_rule_is_stated_in_its_section(
    heading: str, phrases: list[str]
) -> None:
    section = _section(_text(DOC), heading)
    missing = [p for p in phrases if p not in section]
    assert not missing, f"§ {heading!r} no longer says: {missing}"


#: Per skill, the phrase that states how it honours the hold.
_HOLD_BEHAVIOUR = {
    "create-pr": "never for a body that carries",
    "pr-execute": "and leave the draft",
    "pr-ship": "carries no `**Queued, holds this PR:**` item",
}


@pytest.mark.spec("PAD-21-008")
@pytest.mark.parametrize("skill", sorted(_HOLD_BEHAVIOUR), ids=lambda s: s)
def test_the_skills_that_draft_and_undraft_a_pr_honour_the_hold(
    skill: str,
) -> None:
    raw = _text(REPO_ROOT / ".agents" / "skills" / skill / "SKILL.md")
    text = " ".join(raw.split())
    assert "**Queued, holds this PR:**" in text
    assert _HOLD_BEHAVIOUR[skill] in text
    assert "deciding-and-queuing.md` § 7" in text


@pytest.mark.spec("PAD-21-008")
def test_one_check_counts_held_items() -> None:
    section = _section(_text(DOC), "7. What holds a PR")
    assert "grep -cE '^[-*] \\*\\*Queued, holds this PR:\\*\\*'" in section
    assert "re-run `pr-ship`" in section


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
    def test_each_kind_is_named(self, section: str, kind: str) -> None:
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
    def test_each_exclusion_is_named(
        self, section: str, exclusion: str
    ) -> None:
        assert exclusion in section


@pytest.mark.spec("PAD-21-009")
def test_a_rule_mandated_ask_is_a_queued_item_that_holds_its_pr() -> None:
    section = _section(_text(DOC), "7. What holds a PR")
    assert "ADR-0120" in section
    assert "holds its PR" in section


@pytest.mark.spec("PAD-21-010")
def test_the_standing_answer_quotes_and_links_the_maintainer() -> None:
    section = _section(_text(DOC), "8. Past answers carry their reasons")
    assert '"update ADRs in place where appropriate is approved"' in section
    assert (
        "https://github.com/CERTCC/Vultron/issues/6832#issuecomment-"
        in section
    )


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
def test_the_documents_that_held_parts_of_the_rule_point_to_it(
    path: Path,
) -> None:
    assert DOC_NAME in _text(path)


@pytest.mark.spec("PAD-21-013")
def test_agents_md_skill_interaction_rules_points_to_it() -> None:
    section = _section(
        _text(REPO_ROOT / "AGENTS.md"), "Skill Interaction Rules"
    )
    assert DOC_NAME in section


@pytest.mark.spec("PAD-21-005")
def test_gate_2_follows_the_contradicted_rule_handling() -> None:
    doctrine = _text(SHARED / "completeness-doctrine.md")
    match = re.search(r"^### Gate 2.*?(?=^## )", doctrine, re.M | re.S)
    assert match, "no Gate 2 section"
    gate2 = match.group(0)
    assert f"`{DOC_NAME}` § 4" in gate2
    assert "holds in draft" in gate2


@pytest.mark.spec("PAD-21-011")
def test_both_pr_templates_carry_the_decisions_section() -> None:
    guide = _text(SHARED / "pr-body-guide.md")
    assert guide.count("\n## Decisions I made\n") == 2
    assert "**Queued:**" in guide
    create_pr = _text(
        REPO_ROOT / ".agents" / "skills" / "create-pr" / "SKILL.md"
    )
    assert create_pr.count("\n## Decisions I made\n") == 2


@pytest.mark.spec("PAD-21-012", "PAD-21-010")
@pytest.mark.parametrize(
    "phrase",
    [
        # any relaying agent, whatever form the question takes
        "whatever its form",
        'a reviewer\'s "decision for you"',
        "a finding that asks you to pick",
        # an answer sent down keeps its source; the relay's own choice is
        # never the maintainer's
        "a means answer as your choice, a recorded answer with the "
        "maintainer's quote or link",
        "Your own choice is never written as the maintainer's",
        # the brief sets the sub-agent up to filter too
        "queue test (§ 2)",
        "is queued, not decided",
        "marks each of the maintainer's decisions `Maintainer:` with a quote "
        "or link",
    ],
)
def test_the_relay_rule_covers_every_relay_and_its_brief(phrase: str) -> None:
    assert phrase in _section(_text(DOC), "9. Relays filter first")


EPIC_RUN = REPO_ROOT / ".agents" / "skills" / "work-epic-tasks"


def _epic_run_steps() -> dict[str, str]:
    """``work-epic-tasks`` SKILL.md split into its ``### N.`` workflow steps.

    Whitespace is collapsed, so a phrase matches across a line wrap.
    """
    steps = skill_steps(_text(EPIC_RUN / "SKILL.md"))
    return {n: " ".join(body.split()) for n, body in steps.items()}


class TestEpicRunRelaysFilterFirst:
    """``work-epic-tasks`` answers what it can and queues the rest (#6834)."""

    @pytest.mark.spec("PAD-21-012", "PAD-21-010")
    def test_a_means_or_settled_question_is_answered_with_its_source(
        self,
    ) -> None:
        step = _epic_run_steps()["5"]
        assert "`deciding-and-queuing.md` § 9" in step
        assert (
            "Means, or settled by a recorded answer to the same question (§ 8):"
            in step
        )
        assert "your answer and its source" in step
        assert (
            '"my choice" for means, the maintainer\'s quote or link for a '
            "recorded answer" in step
        )

    @pytest.mark.spec("PAD-21-012", "PAD-21-010")
    def test_a_reason_carried_to_a_new_case_is_still_queued(self) -> None:
        step = _epic_run_steps()["5"]
        assert (
            "A recorded reason carried to a new case is answered the same way, "
            "but the item is still listed as queued" in step
        )

    @pytest.mark.spec("PAD-21-012")
    def test_a_question_in_any_form_is_filtered(self) -> None:
        step = _epic_run_steps()["5"]
        assert (
            "a sub-agent that hands up a question in any form (a `Question:` "
            'block, a reviewer\'s "decision for you", a finding that asks you '
            "to pick) is not finished" in step
        )

    @pytest.mark.spec("PAD-21-012", "PAD-21-007")
    def test_an_unsettled_question_is_queued_and_the_wave_keeps_going(
        self,
    ) -> None:
        step = _epic_run_steps()["5"]
        assert "rewrite it one level up" in step
        assert "list the item as queued" in step
        assert (
            'park it instead only when a "no" would discard most of its work'
            in step
        )
        assert "while the wave keeps going" in step

    @pytest.mark.spec("PAD-21-008")
    def test_an_answer_after_the_sub_agent_finished_lands_on_the_pr(
        self,
    ) -> None:
        step = _epic_run_steps()["5"]
        assert "re-mark the item **Answered:** in its PR body yourself" in step
        assert "re-run `pr-ship` on a PR the item held" in step
        assert "already merged becomes a follow-up issue" in step

    @pytest.mark.spec("PAD-21-002", "PAD-21-010")
    @pytest.mark.parametrize(
        "phrase",
        [
            "Apply the queue test in .agents/skills/shared/"
            "deciding-and-queuing.md § 2",
            "A reading of ambiguous rule wording that changes what actors "
            "receive is queued, not decided",
            'only items marked "Maintainer:" with a quote or link are the '
            "maintainer's decisions",
            "you never write it as theirs",
            # the orchestrator applies the marker it tells builders to read
            "mark each maintainer decision it passes on `Maintainer:`",
        ],
    )
    def test_every_sub_agent_prompt_states_the_queue_test_and_sources(
        self, phrase: str
    ) -> None:
        step = _epic_run_steps()["4"]
        assert "Every build, bugfix, and `pr-ship` prompt" in step
        assert phrase in step

    @pytest.mark.spec("PAD-21-012")
    def test_the_report_lists_queued_items_and_answered_questions(
        self,
    ) -> None:
        report = _epic_run_steps()["6"]
        assert "parked, queued, excluded" in report
        assert "answered by you (step 5)" in report
        reference = " ".join(_text(EPIC_RUN / "REFERENCE.md").split())
        assert "parked and queued questions" in reference
        assert "Queued (each item with its PR, answered or not)" in reference


SKILLS = REPO_ROOT / ".agents" / "skills"


@pytest.mark.spec("PAD-21-007")
class TestPlansAreQueuedNotApproved:
    """``work-epic-tasks``, ``bugfix`` and ``plan-issue`` post a plan and proceed.

    A plan stop only asks permission to proceed, so each skill keeps working on
    its plan and queues the plan's gaps instead (Epic #6832, decision 12; #6837).
    """

    #: Wording of the stops this change removed; none may come back.
    _OLD_STOPS = [
        "Always wait for approval",
        "Start nothing before it",
        "Do not begin implementation until the user confirms the plan",
        "Implementation is blocked until the user confirms",
        "These are proposals to confirm",
        "conclusions to confirm",
        "conclusions confirmed",
    ]

    @pytest.mark.parametrize(
        "path",
        [
            "work-epic-tasks/SKILL.md",
            "work-epic-tasks/REFERENCE.md",
            "bugfix/SKILL.md",
            "bugfix/REFERENCE.md",
            "plan-issue/SKILL.md",
            "plan-issue/idea.md",
            "plan-issue/concern.md",
            "plan-issue/epic.md",
        ],
    )
    def test_no_skill_waits_for_plan_approval(self, path: str) -> None:
        text = " ".join(_text(SKILLS / path).split())
        for stop in self._OLD_STOPS:
            assert stop not in text, f"{path} still says {stop!r}"

    def test_the_epic_run_posts_its_plan_and_starts(self) -> None:
        step = _epic_run_steps()["3"]
        assert "post it as a comment on the Epic" in step
        assert "Then claim the Epic (below) and start" in step
        assert "Do not wait for approval" in step
        assert "`deciding-and-queuing.md` § 6" in step

    @pytest.mark.parametrize(
        "gap",
        [
            "an open Epic child left out of the plan",
            "an issue added to the plan that is not a child of the Epic",
            "a reworded criterion",
        ],
    )
    def test_the_epic_run_queues_each_scope_departure(self, gap: str) -> None:
        assert gap in _epic_run_steps()["3"]

    def test_the_epic_run_puts_its_gaps_through_the_queue_test(self) -> None:
        step = _epic_run_steps()["3"]
        assert "queue test (`deciding-and-queuing.md` § 2)" in step
        assert "departs from the Epic's scope, so it is queued" in step
        assert 'Park only the builds a "no" would throw away' in step

    def test_an_exclusion_the_user_may_want_reversed_is_queued(self) -> None:
        steps = _epic_run_steps()
        assert "want reversed is a plan gap: queue it" in steps["1"]
        assert "Ask only if the user could plausibly" not in steps["1"]
        assert "the user could plausibly want reversed is queued" in steps["3"]

    def test_a_mid_run_scope_change_is_queued_not_asked(self) -> None:
        step = _epic_run_steps()["5"]
        assert "queue it as in step 3 and keep going" in step
        assert "Ask the user before any scope change" not in step
        assert "a scope change, queued as in step 3" in step
        assert "Do not work it without asking" not in step

    def test_bugfix_posts_its_briefing_and_proceeds(self) -> None:
        text = _text(SKILLS / "bugfix" / "SKILL.md")
        phase = _section(text, "Phase 3")
        for phrase in [
            "then go on to Phase 4. Do not wait for a confirmation",
            "a comment on the issue",
            "**Queued** — each gap in the plan that the queue test",
            "Every kind the queue test names is queued",
            "fix that departs from the issue",
            "changes what other actors receive beyond what the issue asked",
            "also holds its PR in draft",
            "The briefing itself asks nothing",
            "with its pre-ask check run first",
            'wait only when a "no" would throw away most of the fix',
        ]:
            assert phrase in phase
        assert (
            "Implementation waits for the Phase 3 briefing to be posted, not "
            "for a reply to it" in _section(text, "Constraints")
        )

    def test_plan_issue_posts_its_plan_and_the_docs_pr_is_the_review(
        self,
    ) -> None:
        phase = _section(
            _text(SKILLS / "plan-issue" / "SKILL.md"), "Phase 4", level="###"
        )
        for phrase in [
            "**Post conclusions and proceed**",
            "start Phase 5 without waiting: the docs PR is the review",
            'replaces `grill-me`\'s "Confirm conclusions"',
            "A choice the plan makes that the conversation did not settle goes "
            "through the queue test",
            "holds the docs PR in draft (§ 7)",
            'Stop and wait only when a "no" would throw away most of the plan',
        ]:
            assert phrase in phase
        for companion in ("idea.md", "concern.md"):
            text = " ".join(_text(SKILLS / "plan-issue" / companion).split())
            assert "**Post conclusions**" in text
            assert "The docs PR is the review" in text
        epic = " ".join(_text(SKILLS / "plan-issue" / "epic.md").split())
        assert "Phases A and B are the interview" in epic
        assert "post the final plan and proceed" in epic


@pytest.mark.spec("PAD-19-002")
class TestEpicRunNeverQueuesAConcernOrIdea:
    """A Concern or Idea a sub-agent files goes to `plan-issue`, never the
    run's plan (#6957).

    The maintainer, 2026-12-04: "an agent can't work a concern on its own,
    because it requires human design. if the agent knows what needs to be done,
    it's not a concern, its either a task or a bug" and "concerns and ideas get
    the same treatment in this case (they both require planning), so same rules
    apply".
    """

    def test_a_concern_or_idea_is_never_added_to_the_runs_plan(self) -> None:
        step = _epic_run_steps()["5"]
        assert "A Concern or Idea is never added to the run's plan" in step, (
            "§ 5 should say a Concern or Idea is never added to the plan"
        )

    def test_a_concern_or_idea_goes_to_plan_issue(self) -> None:
        step = _epic_run_steps()["5"]
        assert "it goes to `plan-issue` with the maintainer" in step, (
            "§ 5 should say a Concern or Idea goes to plan-issue"
        )

    def test_if_a_concern_or_idea_blocks_a_task_only_that_task_parks(
        self,
    ) -> None:
        step = _epic_run_steps()["5"]
        assert (
            "If a Concern or Idea blocks a task, park only that task and name "
            "it in the report" in step
        ), "§ 5 should say that only the blocked task parks"

    def test_a_bug_a_sub_agent_files_is_queued(self) -> None:
        step = _epic_run_steps()["5"]
        assert (
            "A Bug a sub-agent files: adding it to the plan is a scope "
            "change, queued as in step 3" in step
        ), "§ 5 should say a Bug is queued as a scope change"

    def test_skill_md_states_bugs_are_queued_and_concerns_ideas_go_to_plan_issue(
        self,
    ) -> None:
        """SKILL.md states the correct handling for Bugs vs Concerns/Ideas."""
        text = " ".join(_text(SKILLS / "work-epic-tasks" / "SKILL.md").split())
        # The scope-change phrase now only applies to Bugs
        assert (
            "A Bug a sub-agent files: adding it to the plan is a scope "
            "change, queued as in step 3" in text
        ), "SKILL.md should say a Bug is a scope change that is queued"
        # Concerns and Ideas go to plan-issue, never queued
        assert "A Concern or Idea is never added to the run's plan" in text, (
            "SKILL.md should say Concerns and Ideas are never added to the plan"
        )

    @pytest.mark.parametrize(
        "path",
        [
            "work-epic-tasks/SKILL.md",
            "work-epic-tasks/REFERENCE.md",
        ],
    )
    def test_no_text_implies_a_concern_or_idea_can_be_queued_into_the_plan(
        self, path: str
    ) -> None:
        """No text implies a Concern or Idea can be queued into the run's
        plan.

        The old wording "Do not work it in this run: adding it to the plan is a
        scope change, queued as in step 3" applied to Concerns and Ideas too.
        That's removed; the scope-change phrase now appears only for Bugs.
        """
        text = " ".join(_text(SKILLS / path).split())
        # The old problematic wording that applied to Concerns/Ideas is gone
        assert (
            "New Concern/Idea/Bug from a sub-agent" not in text
            or "A Concern or Idea is never added to the run's plan" in text
        ), f"{path} must not imply Concerns/Ideas can be queued into the plan"
