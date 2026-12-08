#!/usr/bin/env python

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
"""Where a case copy ahead of the replica's chain waits (SYNC-16-007).

A participant's case is the projection of its ledger, so its case never
reflects an entry its chain does not store (SYNC-16-005).  A copy whose
position is ahead of the chain, the first copy that seeds a replica or one
that would replace a held case, is therefore not adopted when it arrives.
The participant holds the ``Announce(VulnerabilityCase)`` that carried it, as
it was received, on the activity's one
:class:`~vultron.core.models.received_activity_record.ReceivedActivityRecord`
(IO-03-009), and stores the entries the copy reflects as they arrive, without
applying them (SYNC-16-023).  When its chain reaches the copy's position, that
very ``Announce`` is replayed through the inbox as a delivery of its own and
the copy is adopted then, with the chain at its position (SYNC-14-009).

This record is the index that finds it: one row per case, so a newer copy
replaces an older one (SYNC-16-006).  It holds no body, only what the entry
path reads while the copy waits: the copy's position, the genesis hash that
anchors a chain the participant stores before it holds the case
(CLP-08-004), and the ids of the records the copy names but does not carry
(CM-23-016).
"""

from __future__ import annotations

import urllib.parse
from typing import Literal

from pydantic import Field, model_validator

from vultron.core.models.base import (
    CoreRecord,
    NonEmptyString,
    UriString,
    with_record_id,
)
from vultron.core.models.ledger_position import (
    EMPTY_LEDGER_LOG_INDEX,
    LedgerPosition,
)


class HeldCaseCopy(CoreRecord):
    """The one case copy a participant holds until its chain reaches it.

    Attributes:
        case_id: The case the copy is of.
        activity_id: The sender's id for the held ``Announce``; its received
            body is held under ``ReceivedActivityRecord.build_id`` of it.
        log_index: The copy's ``ledgerPosition`` index (SYNC-16-005).
        entry_hash: The copy's ``ledgerPosition`` hash.
        genesis_hash: The copy's per-case genesis hash, which anchors the
            chain until the copy is adopted (CLP-08-004).
        named_record_ids: The ids of the records the copy names but does not
            carry inline, so an entry stored while it waits copies the ones
            it carries (CM-23-016).
    """

    type_: Literal["HeldCaseCopy"] = Field(
        default="HeldCaseCopy",
        validation_alias="type",
        serialization_alias="type",
    )
    case_id: UriString = Field(..., description="URI of the copy's case")
    activity_id: UriString = Field(
        ..., description="The sender's id for the held Announce"
    )
    log_index: int = Field(
        ...,
        ge=EMPTY_LEDGER_LOG_INDEX,
        description="The copy's ledger position index",
    )
    entry_hash: NonEmptyString = Field(
        ..., description="The copy's ledger position hash"
    )
    genesis_hash: NonEmptyString = Field(
        ..., description="The copy's per-case genesis hash"
    )
    named_record_ids: list[NonEmptyString] = Field(
        default_factory=list,
        description="Records the copy names by id but does not carry",
    )

    @property
    def position(self) -> LedgerPosition:
        """The copy's ledger position (SYNC-16-005)."""
        return LedgerPosition(
            log_index=self.log_index, entry_hash=self.entry_hash
        )

    @classmethod
    def build_id(cls, case_id: str) -> str:
        """The receiver's id for the copy of *case_id* it holds."""
        case_slug = urllib.parse.quote(case_id, safe="")
        return f"held-case-copy/{case_slug}"

    @model_validator(mode="before")
    @classmethod
    def _set_id(cls, data: object) -> object:
        """Compute ``id_`` deterministically from the case."""
        if isinstance(data, dict):
            case_id = data.get("case_id")
            if case_id is not None:
                data = with_record_id(data, cls.build_id(case_id))
        return data


__all__ = ["HeldCaseCopy"]
