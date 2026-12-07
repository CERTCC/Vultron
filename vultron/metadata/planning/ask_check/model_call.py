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
"""The model call both readers make, behind one seam tests replace.

:class:`ClaudeCliModelCall` runs ``claude -p`` in ``--bare`` mode: no hooks
(so the check cannot trigger itself), no ``CLAUDE.md``, no auto-memory and no
session history. The cold reader gets no tools and runs in an empty temporary
directory, so the item's text is all it sees. The premise checker gets the
read-only file tools and runs in a snapshot of ``origin/main``.

The model is the ``opus`` alias. It resolved to ``us.anthropic.claude-opus-5-5``
when #6836 was built; every answer reports the model ids that served it
(:attr:`ModelAnswer.models`), so a later drift is visible in the report.
"""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404 - runs the claude CLI with a fixed argv
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

#: The model alias both readers use (a current-generation model, #6836).
MODEL_ALIAS = "opus"

#: Seconds one reader may take before the item goes through with a warning.
DEFAULT_TIMEOUT_SECONDS = 240

#: Set in the child's environment, and honored by the hooks, so a check never
#: checks itself. A person may set it to turn the hooks off for a session.
SKIP_ENV = "VULTRON_ASK_CHECK_SKIP"


class ModelCallError(RuntimeError):
    """The model did not return an answer of the agreed shape."""


@dataclass(frozen=True)
class ModelRequest:
    """One reader's call: what it is told, what it may use, where it runs."""

    system: str
    prompt: str
    schema: Mapping[str, object]
    tools: Sequence[str] = ()
    cwd: Path | None = None
    timeout: float = DEFAULT_TIMEOUT_SECONDS


@dataclass(frozen=True)
class ModelAnswer:
    """The structured answer and the model ids that produced it."""

    data: Mapping[str, object]
    models: tuple[str, ...] = field(default_factory=tuple)


class ModelCall(Protocol):
    """Answer one request or raise :class:`ModelCallError`."""

    def __call__(self, request: ModelRequest) -> ModelAnswer: ...


@dataclass(frozen=True)
class ClaudeCliModelCall:
    """A :class:`ModelCall` that runs the ``claude`` CLI once per request."""

    executable: str = "claude"
    model: str = MODEL_ALIAS

    def argv(self, request: ModelRequest) -> list[str]:
        return [
            self.executable,
            "-p",
            "--bare",
            "--model",
            self.model,
            "--tools",
            ",".join(request.tools),
            "--no-session-persistence",
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(request.schema),
            "--system-prompt",
            request.system,
        ]

    def __call__(self, request: ModelRequest) -> ModelAnswer:
        env = {**os.environ, SKIP_ENV: "1"}
        with tempfile.TemporaryDirectory(prefix="ask-check-") as empty:
            cwd = request.cwd if request.cwd is not None else Path(empty)
            try:
                completed = subprocess.run(  # nosec B603 - fixed argv, no shell
                    self.argv(request),
                    input=request.prompt,
                    capture_output=True,
                    text=True,
                    cwd=cwd,
                    env=env,
                    timeout=request.timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ModelCallError(
                    f"no answer within {request.timeout:g}s"
                ) from exc
            except OSError as exc:
                raise ModelCallError(
                    f"could not run {self.executable}: {exc}"
                ) from exc
        return parse_cli_output(
            completed.returncode, completed.stdout, completed.stderr
        )


class _CliEnvelope(BaseModel):
    """``claude -p --output-format json``'s result; other fields are ignored."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    is_error: bool = False
    result: str | None = None
    structured_output: dict[str, object] | None = None
    model_usage: dict[str, object] = Field(
        default_factory=dict, alias="modelUsage"
    )


def parse_cli_output(returncode: int, stdout: str, stderr: str) -> ModelAnswer:
    """Read ``claude -p --output-format json`` output, or raise why not."""
    if returncode != 0:
        detail = (stderr or stdout).strip().splitlines()
        raise ModelCallError(
            f"claude exited {returncode}: {detail[-1] if detail else 'no output'}"
        )
    try:
        envelope = _CliEnvelope.model_validate_json(stdout)
    except ValidationError as exc:
        raise ModelCallError(
            f"claude printed no JSON envelope ({exc.error_count()} errors)"
        ) from exc
    if envelope.is_error:
        raise ModelCallError(f"claude reported an error: {envelope.result}")
    if envelope.structured_output is None:
        raise ModelCallError("claude returned no structured answer")
    return ModelAnswer(
        data=envelope.structured_output, models=tuple(envelope.model_usage)
    )
