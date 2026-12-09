"""The Stop and AskUserQuestion hooks pick the text, check it, and answer Claude Code.

Each test injects the check; none makes a model call.
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from pydantic import ValidationError

from vultron.metadata.planning.ask_check import (
    CheckReport,
    Finding,
    FindingReason,
    ItemKind,
    ReaderOutcome,
)
from vultron.metadata.planning.ask_check.hooks import (
    AskUserQuestionInput,
    Checker,
    HookOutput,
    PreToolUsePayload,
    ask_user_question_hook,
    render_ask_user_question,
)
from vultron.metadata.planning.ask_check.models import ReaderName


def _ask(payload: Mapping[str, object], check: Checker) -> HookOutput | None:
    return ask_user_question_hook(
        PreToolUsePayload.model_validate(payload), check
    )


def _render(tool_input: Mapping[str, object]) -> str:
    return render_ask_user_question(
        AskUserQuestionInput.model_validate(tool_input)
    )


def _report(*, blocked: bool = False, error: str | None = None) -> CheckReport:
    findings = (
        (
            Finding(
                reason=FindingReason.JARGON, excerpt="RSH-09", explanation="x"
            ),
        )
        if blocked
        else ()
    )
    return CheckReport(
        kind=ItemKind.QUESTION,
        outcomes=(
            ReaderOutcome(reader=ReaderName.COLD_READER, findings=findings),
            ReaderOutcome(reader=ReaderName.PREMISE_CHECKER, error=error),
        ),
    )


class _Check:
    def __init__(self, report: CheckReport) -> None:
        self.report = report
        self.seen: list[tuple[str, ItemKind]] = []

    def __call__(self, text: str, kind: ItemKind) -> CheckReport:
        self.seen.append((text, kind))
        return self.report


ASK_INPUT = {
    "questions": [
        {
            "header": "Notice",
            "question": "Send the notice?",
            "options": [
                {"label": "Send", "description": "an answer is owed"},
                {"label": "Skip", "description": ""},
            ],
        },
    ]
}


def test_render_ask_user_question_includes_options() -> None:
    assert _render(ASK_INPUT) == (
        "[Notice]\nSend the notice?\n1. Send: an answer is owed\n2. Skip"
    )


def test_render_ask_user_question_rejects_malformed_input() -> None:
    with pytest.raises(ValidationError):
        _render({"questions": "x"})


def test_ask_hook_denies_a_failing_question() -> None:
    check = _Check(_report(blocked=True))
    out = _ask(
        {"tool_name": "AskUserQuestion", "tool_input": ASK_INPUT}, check
    )
    assert out is not None
    decision = out["hookSpecificOutput"]
    assert isinstance(decision, dict)
    assert decision["permissionDecision"] == "deny"
    assert "[jargon]" in decision["permissionDecisionReason"]
    assert "1. Send: an answer is owed" in check.seen[0][0]


def test_ask_hook_allows_a_clean_question() -> None:
    payload = {"tool_name": "AskUserQuestion", "tool_input": ASK_INPUT}
    assert _ask(payload, _Check(_report())) is None


@pytest.mark.parametrize(
    "payload",
    [
        {"tool_name": "Bash", "tool_input": ASK_INPUT},
        {"tool_name": "AskUserQuestion", "tool_input": {"questions": []}},
    ],
)
def test_ask_hook_ignores_other_calls(payload: dict[str, object]) -> None:
    check = _Check(_report(blocked=True))
    assert _ask(payload, check) is None
    assert check.seen == []


def test_ask_hook_rejects_malformed_payload() -> None:
    with pytest.raises(ValidationError):
        _ask(
            {"tool_name": "AskUserQuestion", "tool_input": "bad"},
            _Check(_report()),
        )


def test_ask_hook_denial_carries_a_reader_warning() -> None:
    out = _ask(
        {"tool_name": "AskUserQuestion", "tool_input": ASK_INPUT},
        _Check(_report(blocked=True, error="timeout")),
    )
    assert out is not None
    decision = out["hookSpecificOutput"]
    assert isinstance(decision, dict)
    assert decision["permissionDecision"] == "deny"
    assert "timeout" in str(out["systemMessage"])


def test_ask_hook_pass_carries_a_reader_warning() -> None:
    payload = {"tool_name": "AskUserQuestion", "tool_input": ASK_INPUT}
    out = _ask(payload, _Check(_report(error="timeout")))
    assert out == {
        "systemMessage": (
            "ask-check: the premise checker could not check this question"
            " and let it through: timeout"
        )
    }
