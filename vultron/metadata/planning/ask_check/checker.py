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
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from vultron.metadata.planning.ask_check.main_tree import (
    MainTreeError,
    MainTreeSource,
)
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
from vultron.primitives import NonEmptyString

_BLOCKING_STATUS: dict[str, FindingReason] = {
    "false": FindingReason.FALSE_PREMISE,
    "half-true": FindingReason.HALF_TRUE_PREMISE,
}


class EmptyTextError(ValueError):
    """The text to check is blank."""


class _ColdFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: FindingReason
    excerpt: str
    explanation: NonEmptyString


class _ColdAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[_ColdFinding]


class _Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: str
    status: Literal["true", "false", "half-true", "unverifiable"]
    evidence: str
    explanation: NonEmptyString

    @model_validator(mode="after")
    def _blocking_claim_cites_evidence(self) -> Self:
        # AC-2: a claim that blocks the item must say what the repository shows.
        if self.status in _BLOCKING_STATUS and not self.evidence.strip():
            raise ValueError(f"a {self.status} claim must cite its evidence")
        return self


class _PremiseAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[_Claim]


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
    return ReaderOutcome(
        reader=ReaderName.COLD_READER,
        findings=tuple(
            Finding(
                reason=f.reason,
                excerpt=f.excerpt.strip() or None,
                explanation=f.explanation,
            )
            for f in parsed.findings
            if f.reason in allowed
        ),
        warning=(
            f"set aside findings with reasons not checked for a {kind.value}: {stray}"
            if stray
            else None
        ),
        models=answer.models,
    )


def run_premise_checker(
    text: str,
    kind: ItemKind,
    model_call: ModelCall,
    main_tree: MainTreeSource,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> ReaderOutcome:
    """Check each factual claim in ``text`` against a snapshot of ``main``.

    The reader runs in the directory ``main_tree`` makes, never in a working
    tree, so a checkout behind ``main`` cannot make a true premise look
    false (#6866). A snapshot that cannot be made fails the reader.
    """
    try:
        with main_tree() as tree:
            request = ModelRequest(
                system=PREMISE_CHECKER_SYSTEM,
                prompt=premise_checker_prompt(text, kind, tree.revision),
                schema=PREMISE_CHECKER_SCHEMA,
                tools=PREMISE_CHECKER_TOOLS,
                cwd=tree.path,
                timeout=timeout,
            )
            answer = model_call(request)
            warning = tree.warning
        parsed = _PremiseAnswer.model_validate(answer.data)
    except (MainTreeError, ModelCallError, ValidationError) as exc:
        return _failed(ReaderName.PREMISE_CHECKER, exc)
    return ReaderOutcome(
        reader=ReaderName.PREMISE_CHECKER,
        findings=tuple(
            Finding(
                reason=_BLOCKING_STATUS[claim.status],
                excerpt=claim.claim.strip() or None,
                explanation=claim.explanation,
                evidence=claim.evidence.strip(),
            )
            for claim in parsed.claims
            if claim.status in _BLOCKING_STATUS
        ),
        warning=warning,
        models=answer.models,
    )


def check_text(
    text: str,
    kind: ItemKind,
    *,
    model_call: ModelCall,
    main_tree: MainTreeSource,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> CheckReport:
    """Run the cold reader and the premise checker on ``text`` at the same time.

    Raises :class:`EmptyTextError` on blank text: there is nothing for the
    maintainer to read, so nothing to let through either.
    """
    if not text.strip():
        raise EmptyTextError("ask-check: the text to check is empty")
    with ThreadPoolExecutor(max_workers=2) as pool:
        cold = pool.submit(
            run_cold_reader, text, kind, model_call, timeout=timeout
        )
        premise = pool.submit(
            run_premise_checker,
            text,
            kind,
            model_call,
            main_tree,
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
