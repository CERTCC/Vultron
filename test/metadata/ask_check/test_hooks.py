"""The Stop and AskUserQuestion hooks pick the text, check it, and answer Claude Code.

Each test injects the check; none makes a model call.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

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
    MAX_STOP_BLOCKS,
    AskUserQuestionInput,
    Checker,
    HookOutput,
    PreToolUsePayload,
    StopPayload,
    ask_user_question_hook,
    ends_with_question,
    last_reply,
    render_ask_user_question,
    stop_hook,
)
from vultron.metadata.planning.ask_check.models import ReaderName

QUESTION = "I changed the parser.\n\nShould the notice still go out?"


def _stop(
    payload: Mapping[str, object], check: Checker, state_dir: Path
) -> HookOutput | None:
    return stop_hook(
        StopPayload.model_validate({"session_id": "s", **payload}),
        check,
        state_dir,
    )


def _last(payload: Mapping[str, object]) -> str:
    return last_reply(
        StopPayload.model_validate({"session_id": "s", **payload})
    )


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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (QUESTION, True),
        ("Done.\n\nQuestion: which store?\nRecommended: 1", True),
        ("**Question:** which store", True),
        ("Done. Was it hard? No.\n\nAll tests pass.", False),
        ("Done.\n\n```python\nx = a ? b : c\n```", False),
        ("Is this a question?\n\n```\ncode\n```", True),
        ("", False),
        # A ``?`` inside inline code or a URL query string asks nothing.
        ("Done.\n\nThe guard is `x ? y : z` now.", False),
        ("Done.\n\nSee ``a ? b`` for the rule.", False),
        (
            "Done.\n\nSearch https://github.com/o/r/issues?q=is%3Aopen for it.",
            False,
        ),
        ("Done.\n\nSee [the list](https://example.org/a?b=1).", False),
        # A code span may wrap onto the paragraph's next line.
        ("Done.\n\nSee https://x.org/a?b=1\nand `c?\nd` there.", False),
        # A real question beside one of them still counts.
        ("Done.\n\nKeep `x ? y : z`, or drop it?", True),
        ("Did you read https://example.org/a?", True),
        ("Did you read https://example.org/a?b=1?", True),
        # The scheme may be in capitals, and a URL may hold a balanced (...).
        ("Done.\n\nSee HTTPS://x.org/a?b=1 now.", False),
        ("Done.\n\nSee https://en.wikipedia.org/wiki/F_(b)?x=1 now.", False),
        ("Did you read https://en.wikipedia.org/wiki/F_(b)?", True),
        ("Did you read (https://x.org/a)?", True),
        # A URL with no scheme is not recognized, and an unclosed backtick
        # opens no code span, so the ``?`` still counts.
        ("Done.\n\nSee www.example.org/?q=1 now.", True),
        ("Is `this ok?", True),
    ],
)
def test_ends_with_question(text: str, expected: bool) -> None:
    assert ends_with_question(text) is expected


def _transcript(tmp_path: Path, entries: list[dict[str, object]]) -> Path:
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n\n")
    return path


def _assistant(*texts: str) -> dict[str, object]:
    return {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": t} for t in texts]},
    }


def test_last_reply_prefers_payload_field(tmp_path: Path) -> None:
    assert (
        _last({"last_assistant_message": "hi?", "transcript_path": "x"})
        == "hi?"
    )


def test_last_reply_reads_transcript_since_last_user_turn(
    tmp_path: Path,
) -> None:
    path = _transcript(
        tmp_path,
        [
            _assistant("old turn"),
            {"type": "user", "message": {"content": "go"}},
            _assistant("first part"),
            {
                "type": "assistant",
                "message": {"content": [{"type": "tool_use"}]},
            },
            {"type": "system"},
            _assistant("second part?"),
        ],
    )
    assert (
        _last({"transcript_path": str(path)}) == "first part\n\nsecond part?"
    )


def test_last_reply_empty_without_source() -> None:
    assert _last({}) == ""


def test_stop_skips_a_reply_that_asks_nothing(tmp_path: Path) -> None:
    check = _Check(_report(blocked=True))
    assert (
        _stop({"last_assistant_message": "All done."}, check, tmp_path) is None
    )
    assert check.seen == []


def test_stop_passes_a_clean_question(tmp_path: Path) -> None:
    check = _Check(_report())
    assert _stop({"last_assistant_message": QUESTION}, check, tmp_path) is None
    assert check.seen == [(QUESTION, ItemKind.QUESTION)]


def test_stop_blocks_with_findings(tmp_path: Path) -> None:
    out = _stop(
        {"last_assistant_message": QUESTION, "session_id": "s"},
        _Check(_report(blocked=True)),
        tmp_path,
    )
    assert out is not None
    assert out["decision"] == "block"
    assert "[jargon]" in str(out["reason"])


def test_stop_warns_when_a_reader_failed(tmp_path: Path) -> None:
    out = _stop(
        {"last_assistant_message": QUESTION},
        _Check(_report(error="timeout")),
        tmp_path,
    )
    assert out is not None
    assert "decision" not in out
    assert "timeout" in str(out["systemMessage"])


def test_stop_lets_question_through_after_max_rewrites(tmp_path: Path) -> None:
    check = _Check(_report(blocked=True))
    first = {"last_assistant_message": QUESTION, "session_id": "s"}
    again = {**first, "stop_hook_active": True}
    outputs = [_stop(first, check, tmp_path)]
    outputs += [_stop(again, check, tmp_path) for _ in range(MAX_STOP_BLOCKS)]
    assert [o and o.get("decision") for o in outputs[:MAX_STOP_BLOCKS]] == [
        "block"
    ] * MAX_STOP_BLOCKS
    last = outputs[-1]
    assert last is not None
    assert "decision" not in last
    assert "goes through unchecked" in str(last["systemMessage"])
    # A fresh stop (not a rewrite) starts the count again.
    restart = _stop(first, check, tmp_path)
    assert restart is not None
    assert restart["decision"] == "block"


def test_stop_lets_the_last_rewrite_through_without_a_check(
    tmp_path: Path,
) -> None:
    # The count is read first, so the rewrite after the last block costs no
    # check: the check runs once per block and never once more.
    check = _Check(_report(blocked=True))
    first = {"last_assistant_message": QUESTION, "session_id": "s"}
    again = {**first, "stop_hook_active": True}
    _stop(first, check, tmp_path)
    for _ in range(MAX_STOP_BLOCKS - 1):
        _stop(again, check, tmp_path)
    assert len(check.seen) == MAX_STOP_BLOCKS
    out = _stop(again, check, tmp_path)
    assert out is not None
    assert "decision" not in out
    assert len(check.seen) == MAX_STOP_BLOCKS
    assert not (tmp_path / "s.stop-blocks").exists()


def test_stop_reply_with_no_question_clears_the_count(tmp_path: Path) -> None:
    # A stale count would otherwise let a later question through unchecked
    # whenever another Stop hook sets ``stop_hook_active``.
    payload = {"last_assistant_message": QUESTION, "session_id": "s"}
    _stop(payload, _Check(_report(blocked=True)), tmp_path)
    assert (tmp_path / "s.stop-blocks").exists()
    done = {"last_assistant_message": "Done.", "session_id": "s"}
    check = _Check(_report())
    assert _stop({**done, "stop_hook_active": True}, check, tmp_path) is None
    assert check.seen == []
    assert not (tmp_path / "s.stop-blocks").exists()


def test_stop_pass_resets_the_count(tmp_path: Path) -> None:
    payload = {"last_assistant_message": QUESTION, "session_id": "s"}
    _stop(payload, _Check(_report(blocked=True)), tmp_path)
    _stop({**payload, "stop_hook_active": True}, _Check(_report()), tmp_path)
    assert not (tmp_path / "s.stop-blocks").exists()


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


@pytest.mark.parametrize("session_id", ["../../x", "a/b", "", "a.b"])
def test_stop_payload_refuses_a_session_id_that_is_not_a_file_name(
    session_id: str,
) -> None:
    with pytest.raises(ValidationError):
        StopPayload.model_validate({"session_id": session_id})


def test_stop_payload_requires_a_session_id() -> None:
    with pytest.raises(ValidationError):
        StopPayload.model_validate({"last_assistant_message": QUESTION})


def test_stop_rewrite_with_no_counter_starts_at_one(tmp_path: Path) -> None:
    payload = {"last_assistant_message": QUESTION, "stop_hook_active": True}
    out = _stop(payload, _Check(_report(blocked=True)), tmp_path)
    assert out is not None
    assert out["decision"] == "block"
    assert (tmp_path / "s.stop-blocks").read_text() == "1"


def test_stop_block_carries_a_reader_warning(tmp_path: Path) -> None:
    out = _stop(
        {"last_assistant_message": QUESTION},
        _Check(_report(blocked=True, error="timeout")),
        tmp_path,
    )
    assert out is not None
    assert out["decision"] == "block"
    assert "timeout" in str(out["systemMessage"])


def test_stop_state_dir_is_private(tmp_path: Path) -> None:
    state = tmp_path / "state"
    _stop(
        {"last_assistant_message": QUESTION},
        _Check(_report(blocked=True)),
        state,
    )
    assert state.stat().st_mode & 0o777 == 0o700


def test_ask_hook_pass_carries_a_reader_warning() -> None:
    payload = {"tool_name": "AskUserQuestion", "tool_input": ASK_INPUT}
    out = _ask(payload, _Check(_report(error="timeout")))
    assert out == {
        "systemMessage": (
            "ask-check: the premise checker could not check this question"
            " and let it through: timeout"
        )
    }
