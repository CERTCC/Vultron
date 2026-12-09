"""``ask-check check`` exit codes, ``ask-check hook`` safety, and the hook wiring."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from test.metadata.ask_check._fakes import (
    TIMEOUT,
    FakeModelCall,
    cold_finding,
    fake_main_tree,
)
from vultron.metadata.base import repo_root
from vultron.metadata.planning.ask_check import (
    ModelAnswer,
    ModelRequest,
)
from vultron.metadata.planning.ask_check.cli import main, run_hook
from vultron.metadata.planning.ask_check.model_call import SKIP_ENV


def _run(
    capsys: pytest.CaptureFixture[str], fake: FakeModelCall, argv: list[str]
) -> tuple[int, str, str]:
    code = main(argv, model_call=fake, main_tree=fake_main_tree)
    out, err = capsys.readouterr()
    return code, out, err


@pytest.fixture
def item(tmp_path: Path) -> Path:
    path = tmp_path / "item.txt"
    path.write_text("Should the notice go out?")
    return path


def test_check_passes(capsys: pytest.CaptureFixture[str], item: Path) -> None:
    code, out, _ = _run(capsys, FakeModelCall(), ["check", str(item)])
    assert code == 0
    assert "question passed (test-model-5-5)" in out


def test_check_blocks(capsys: pytest.CaptureFixture[str], item: Path) -> None:
    fake = FakeModelCall(cold=cold_finding("bare-id"))
    code, out, _ = _run(capsys, fake, ["check", "--kind", "item", str(item)])
    assert code == 1
    assert "this item back" in out


def test_check_warns_and_passes_on_failure(
    capsys: pytest.CaptureFixture[str], item: Path
) -> None:
    code, _, err = _run(
        capsys, FakeModelCall(premise=TIMEOUT), ["check", str(item)]
    )
    assert code == 0
    assert "premise checker could not check" in err


def test_check_reads_stdin_and_refuses_blank(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("   "))
    code, _, err = _run(capsys, FakeModelCall(), ["check"])
    assert code == 2
    assert "empty" in err


def test_hook_prints_decision(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(SKIP_ENV, raising=False)
    payload = {
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "Send it?"}]},
    }
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    code, out, _ = _run(
        capsys,
        FakeModelCall(cold=cold_finding("jargon")),
        ["hook", "ask-user-question"],
    )
    assert code == 0
    decision = json.loads(out)["hookSpecificOutput"]["permissionDecision"]
    assert decision == "deny"


def _blocking_check(text: str, kind: object) -> object:
    raise AssertionError("must not run")


def test_hook_does_nothing_when_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(SKIP_ENV, "1")
    assert run_hook("ask-user-question", "{}", _blocking_check) is None  # type: ignore[arg-type]


@pytest.mark.parametrize("stdin", ["not json", "[]"])
def test_hook_failure_lets_text_through(
    monkeypatch: pytest.MonkeyPatch, stdin: str
) -> None:
    monkeypatch.delenv(SKIP_ENV, raising=False)
    out = run_hook("ask-user-question", stdin, _blocking_check)  # type: ignore[arg-type]
    assert out is not None
    assert "let the text through" in str(out["systemMessage"])


def test_settings_wire_only_the_ask_user_question_hook() -> None:
    settings = json.loads(
        (repo_root() / ".claude" / "settings.json").read_text()
    )
    hooks = settings["hooks"]
    (ask,) = hooks["PreToolUse"]
    assert ask["matcher"] == "AskUserQuestion"
    assert ask["hooks"][0]["command"].endswith(
        "ask_check hook ask-user-question"
    )
    # A Stop hook fires after the reply is on screen, so a rewrite would
    # change a question the maintainer is already answering.
    commands = [
        hook["command"]
        for entries in hooks.values()
        for entry in entries
        for hook in entry["hooks"]
    ]
    assert [c for c in commands if "ask_check" in c] == [
        ask["hooks"][0]["command"]
    ]


def test_hook_rejects_the_retired_stop_event() -> None:
    with pytest.raises(SystemExit):
        main(["hook", "stop"], model_call=FakeModelCall())


def test_check_unreadable_file_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code, _, err = _run(
        capsys, FakeModelCall(), ["check", str(tmp_path / "gone")]
    )
    assert code == 2
    assert "cannot read" in err


class _Crashing:
    def __call__(self, request: ModelRequest) -> ModelAnswer:
        raise RuntimeError("boom")


def test_check_unexpected_failure_lets_text_through(
    capsys: pytest.CaptureFixture[str], item: Path
) -> None:
    code = main(
        ["check", str(item)], model_call=_Crashing(), main_tree=fake_main_tree
    )
    out, err = capsys.readouterr()
    assert code == 0
    assert out == ""
    assert "let the text through" in err
    assert "boom" in err
