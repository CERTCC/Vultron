"""``ask-check check`` exit codes, ``ask-check hook`` safety, and the hook wiring."""

from __future__ import annotations

import io
import json
from functools import partial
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
    CheckReport,
    ItemKind,
    ModelAnswer,
    ModelRequest,
    check_text,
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
    tmp_path: Path,
) -> None:
    monkeypatch.delenv(SKIP_ENV, raising=False)
    monkeypatch.setattr(
        "vultron.metadata.planning.ask_check.cli.STATE_DIR", tmp_path
    )
    payload = {"last_assistant_message": "Send it?", "session_id": "s"}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    code, out, _ = _run(
        capsys, FakeModelCall(cold=cold_finding("jargon")), ["hook", "stop"]
    )
    assert code == 0
    assert json.loads(out)["decision"] == "block"


def _blocking_check(text: str, kind: object) -> object:
    raise AssertionError("must not run")


def test_hook_does_nothing_when_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(SKIP_ENV, "1")
    assert run_hook("stop", "{}", _blocking_check) is None  # type: ignore[arg-type]


@pytest.mark.parametrize("stdin", ["not json", "[]"])
def test_hook_failure_lets_text_through(
    monkeypatch: pytest.MonkeyPatch, stdin: str
) -> None:
    monkeypatch.delenv(SKIP_ENV, raising=False)
    out = run_hook("ask-user-question", stdin, _blocking_check)  # type: ignore[arg-type]
    assert out is not None
    assert "let the text through" in str(out["systemMessage"])


def test_settings_wire_both_hooks() -> None:
    settings = json.loads(
        (repo_root() / ".claude" / "settings.json").read_text()
    )
    hooks = settings["hooks"]
    (stop,) = hooks["Stop"]
    assert stop["hooks"][0]["command"].endswith("ask_check hook stop")
    (ask,) = hooks["PreToolUse"]
    assert ask["matcher"] == "AskUserQuestion"
    assert ask["hooks"][0]["command"].endswith(
        "ask_check hook ask-user-question"
    )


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


def _stop_payload(session_id: str = "s") -> str:
    return json.dumps(
        {"last_assistant_message": "Send it?", "session_id": session_id}
    )


def test_hook_corrupt_counter_lets_text_through(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(SKIP_ENV, raising=False)
    (tmp_path / "s.stop-blocks").write_text("not a number")
    payload = json.dumps(
        {
            "last_assistant_message": "Send it?",
            "session_id": "s",
            "stop_hook_active": True,
        }
    )
    check = partial(_fake_check, blocked=True)
    out = run_hook("stop", payload, check, tmp_path)
    assert out is not None
    assert "decision" not in out
    assert "let the text through" in str(out["systemMessage"])


def test_hook_counter_write_failure_lets_text_through(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(SKIP_ENV, raising=False)
    state = tmp_path / "state"
    state.write_text("a file, not a directory")
    out = run_hook(
        "stop", _stop_payload(), partial(_fake_check, blocked=True), state
    )
    assert out is not None
    assert "decision" not in out
    assert "let the text through" in str(out["systemMessage"])


def test_hook_bad_session_id_lets_text_through(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(SKIP_ENV, raising=False)
    out = run_hook(
        "stop",
        _stop_payload("../../x"),
        partial(_fake_check, blocked=True),
        tmp_path,
    )
    assert out is not None
    assert "let the text through" in str(out["systemMessage"])
    assert list(tmp_path.iterdir()) == []


def _fake_check(text: str, kind: ItemKind, *, blocked: bool) -> CheckReport:
    fake = FakeModelCall(
        cold=cold_finding("jargon") if blocked else {"findings": []}
    )
    return check_text(text, kind, model_call=fake, main_tree=fake_main_tree)
