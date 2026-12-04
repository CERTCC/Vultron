"""The claude CLI call: bare mode, the reader's tools, and every failure shape.

``subprocess.run`` is replaced; no test makes a real model call.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from vultron.metadata.planning.ask_check import (
    MODEL_ALIAS,
    ClaudeCliModelCall,
    ModelCallError,
    ModelRequest,
)
from vultron.metadata.planning.ask_check.model_call import (
    SKIP_ENV,
    parse_cli_output,
)

SCHEMA = {"type": "object"}


def _envelope(**fields: object) -> str:
    base: dict[str, object] = {
        "is_error": False,
        "structured_output": {"findings": []},
        "modelUsage": {"us.anthropic.claude-opus-5-5": {}},
    }
    base.update(fields)
    return json.dumps(base)


def test_model_is_the_current_generation_alias() -> None:
    assert MODEL_ALIAS == "opus"
    argv = ClaudeCliModelCall().argv(
        ModelRequest(system="s", prompt="p", schema=SCHEMA)
    )
    assert argv[argv.index("--model") + 1] == "opus"


def test_argv_is_bare_and_gives_the_cold_reader_no_tools() -> None:
    argv = ClaudeCliModelCall().argv(
        ModelRequest(system="sys", prompt="p", schema=SCHEMA)
    )
    assert "--bare" in argv
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--system-prompt") + 1] == "sys"
    assert json.loads(argv[argv.index("--json-schema") + 1]) == SCHEMA
    assert "p" not in argv  # the prompt goes on stdin


def test_argv_names_the_premise_checker_tools() -> None:
    request = ModelRequest(
        system="s", prompt="p", schema=SCHEMA, tools=("Read", "Grep")
    )
    argv = ClaudeCliModelCall().argv(request)
    assert argv[argv.index("--tools") + 1] == "Read,Grep"


def test_parse_reads_answer_and_models() -> None:
    answer = parse_cli_output(0, _envelope(), "")
    assert answer.data == {"findings": []}
    assert answer.models == ("us.anthropic.claude-opus-5-5",)


@pytest.mark.parametrize(
    ("returncode", "stdout", "stderr", "match"),
    [
        (1, "", "auth failed\n", "exited 1: auth failed"),
        (1, "", "", "no output"),
        (0, "not json", "", "no JSON envelope"),
        (0, "[]", "", "no JSON envelope"),
        (0, _envelope(is_error=True, result="overloaded"), "", "overloaded"),
        (0, _envelope(structured_output=None), "", "no structured answer"),
    ],
)
def test_parse_failures_raise(
    returncode: int, stdout: str, stderr: str, match: str
) -> None:
    with pytest.raises(ModelCallError, match=match):
        parse_cli_output(returncode, stdout, stderr)


def test_call_runs_in_empty_dir_without_hooks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}

    def fake_run(
        argv: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        cwd = Path(str(kwargs["cwd"]))
        seen.update(kwargs, listing=list(cwd.iterdir()))
        return subprocess.CompletedProcess(argv, 0, _envelope(), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    ClaudeCliModelCall()(
        ModelRequest(system="s", prompt="the text", schema=SCHEMA)
    )
    assert seen["input"] == "the text"
    assert seen["listing"] == []
    env = seen["env"]
    assert isinstance(env, dict)
    assert env[SKIP_ENV] == "1"


def test_call_uses_the_given_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: dict[str, object] = {}

    def fake_run(
        argv: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        seen.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, _envelope(), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    ClaudeCliModelCall()(
        ModelRequest(system="s", prompt="p", schema=SCHEMA, cwd=tmp_path)
    )
    assert seen["cwd"] == tmp_path


@pytest.mark.parametrize(
    ("raised", "match"),
    [
        (subprocess.TimeoutExpired(["claude"], 5), "no answer within 5s"),
        (FileNotFoundError("claude"), "could not run claude"),
    ],
)
def test_call_failures_raise_model_call_error(
    monkeypatch: pytest.MonkeyPatch, raised: Exception, match: str
) -> None:
    def fake_run(
        argv: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        raise raised

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ModelCallError, match=match):
        ClaudeCliModelCall()(
            ModelRequest(system="s", prompt="p", schema=SCHEMA, timeout=5)
        )
