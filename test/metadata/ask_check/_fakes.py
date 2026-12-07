"""A scripted ModelCall: no test of ask-check makes a real model call."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from vultron.metadata.planning.ask_check import (
    ModelAnswer,
    ModelCallError,
    ModelRequest,
)
from vultron.metadata.planning.ask_check.main_tree import MainTree

#: Where :func:`fake_main_tree` says ``main`` is, and at which commit.
MAIN_PATH = Path("/main-snapshot")
MAIN_REVISION = "0123456789abcdef0123456789abcdef01234567"


@contextmanager
def fake_main_tree() -> Iterator[MainTree]:
    """A :data:`MainTreeSource` that makes no snapshot: no test runs git here."""
    yield MainTree(MAIN_PATH, MAIN_REVISION)


Scripted = Mapping[str, object] | Exception


@dataclass
class FakeModelCall:
    """Answers the cold reader (no tools) and the premise checker (tools) apart."""

    cold: Scripted = field(default_factory=lambda: {"findings": []})
    premise: Scripted = field(default_factory=lambda: {"claims": []})
    requests: list[ModelRequest] = field(default_factory=list)

    def __call__(self, request: ModelRequest) -> ModelAnswer:
        self.requests.append(request)
        scripted = self.premise if request.tools else self.cold
        if isinstance(scripted, Exception):
            raise scripted
        return ModelAnswer(data=scripted, models=("test-model-5-5",))

    def request_for(self, *, premise: bool) -> ModelRequest:
        return next(r for r in self.requests if bool(r.tools) is premise)


def cold_finding(reason: str, excerpt: str = "RSH-09") -> dict[str, object]:
    return {
        "findings": [
            {"reason": reason, "excerpt": excerpt, "explanation": "unclear"}
        ]
    }


def claim(status: str, evidence: str | None = "a.py:1") -> dict[str, object]:
    entry: dict[str, object] = {
        "claim": "the parser drops proof",
        "status": status,
        "explanation": "only three senders",
    }
    if evidence is not None:
        entry["evidence"] = evidence
    return {"claims": [entry]}


TIMEOUT = ModelCallError("no answer within 240s")
