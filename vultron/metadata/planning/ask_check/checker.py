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
"""Run both readers on one item and combine their verdicts (#6832 decision 11).

:func:`check_text` is the one entry point: the CLI, the ``Stop`` hook, the
``AskUserQuestion`` hook and the review queue's enqueue step (#6838) all call
it with the exact text the maintainer will see. The two readers run at the
same time, so the check takes as long as the slower one.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from vultron.metadata.planning.ask_check.model_call import (
    DEFAULT_TIMEOUT_SECONDS,
    ModelCall,
    ModelCallError,
    ModelRequest,
)
from vultron.metadata.planning.ask_check.models import (
    CheckReport,
    Finding,
    FindingReason,
    ItemKind,
    ReaderName,
    ReaderOutcome,
)
from vultron.metadata.planning.ask_check.prompts import (
    COLD_READER_SYSTEM,
    PREMISE_CHECKER_SCHEMA,
    PREMISE_CHECKER_SYSTEM,
    PREMISE_CHECKER_TOOLS,
    cold_reader_prompt,
    cold_reader_reasons,
    cold_reader_schema,
    premise_checker_prompt,
)


class _ColdFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: FindingReason
    excerpt: str
    explanation: str


class _ColdAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[_ColdFinding]


class _Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: str
    status: Literal["true", "false", "half-true", "unverifiable"]
    evidence: str | None = None
    explanation: str


class _PremiseAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[_Claim]


_BLOCKING_STATUS: dict[str, FindingReason] = {
    "false": FindingReason.FALSE_PREMISE,
    "half-true": FindingReason.HALF_TRUE_PREMISE,
}


def run_cold_reader(
    text: str,
    kind: ItemKind,
    model_call: ModelCall,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> ReaderOutcome:
    """Read ``text`` with no tools and no context; report what would stop a reader."""
    request = ModelRequest(
        system=COLD_READER_SYSTEM,
        prompt=cold_reader_prompt(text, kind),
        schema=cold_reader_schema(kind),
        timeout=timeout,
    )
    try:
        answer = model_call(request)
        parsed = _ColdAnswer.model_validate(answer.data)
    except (ModelCallError, ValidationError) as exc:
        return _failed(ReaderName.COLD_READER, exc)
    allowed = cold_reader_reasons(kind)
    stray = sorted(
        {f.reason.value for f in parsed.findings if f.reason not in allowed}
    )
    if stray:
        return ReaderOutcome(
            reader=ReaderName.COLD_READER,
            error=f"answered with reasons not checked for a {kind.value}: {stray}",
            models=answer.models,
        )
    return ReaderOutcome(
        reader=ReaderName.COLD_READER,
        findings=tuple(
            Finding(
                reason=f.reason, excerpt=f.excerpt, explanation=f.explanation
            )
            for f in parsed.findings
        ),
        models=answer.models,
    )


def run_premise_checker(
    text: str,
    kind: ItemKind,
    model_call: ModelCall,
    repo_root: Path,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> ReaderOutcome:
    """Check each factual claim in ``text`` against the repository at ``repo_root``."""
    request = ModelRequest(
        system=PREMISE_CHECKER_SYSTEM,
        prompt=premise_checker_prompt(text, kind),
        schema=PREMISE_CHECKER_SCHEMA,
        tools=PREMISE_CHECKER_TOOLS,
        cwd=repo_root,
        timeout=timeout,
    )
    try:
        answer = model_call(request)
        parsed = _PremiseAnswer.model_validate(answer.data)
    except (ModelCallError, ValidationError) as exc:
        return _failed(ReaderName.PREMISE_CHECKER, exc)
    return ReaderOutcome(
        reader=ReaderName.PREMISE_CHECKER,
        findings=tuple(
            Finding(
                reason=_BLOCKING_STATUS[claim.status],
                excerpt=claim.claim,
                explanation=claim.explanation,
                evidence=claim.evidence or "none cited",
            )
            for claim in parsed.claims
            if claim.status in _BLOCKING_STATUS
        ),
        models=answer.models,
    )


def check_text(
    text: str,
    kind: ItemKind,
    *,
    model_call: ModelCall,
    repo_root: Path,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> CheckReport:
    """Run the cold reader and the premise checker on ``text`` at the same time.

    Raises :class:`ValueError` on blank text: there is nothing for the
    maintainer to read, so nothing to let through either.
    """
    if not text.strip():
        raise ValueError("ask-check: the text to check is empty")
    with ThreadPoolExecutor(max_workers=2) as pool:
        cold = pool.submit(
            run_cold_reader, text, kind, model_call, timeout=timeout
        )
        premise = pool.submit(
            run_premise_checker,
            text,
            kind,
            model_call,
            repo_root,
            timeout=timeout,
        )
        return CheckReport(
            kind=kind, outcomes=(cold.result(), premise.result())
        )


def _failed(reader: ReaderName, exc: Exception) -> ReaderOutcome:
    if isinstance(exc, ValidationError):
        detail = (
            f"answer was not the agreed shape ({exc.error_count()} errors)"
        )
    else:
        detail = str(exc)
    return ReaderOutcome(reader=reader, error=detail)
