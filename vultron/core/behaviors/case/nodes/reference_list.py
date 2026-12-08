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

"""Attach and detach an object reference on a case's reference lists.

A ``VulnerabilityCase`` holds its notes and its vulnerability reports as lists of
references.  Adding or removing one is the same edit on a different list, so the
edit lives in one base (:class:`CaseReferenceEditNode`) with a pending-check
twin (:class:`CaseReferenceEditPendingNode`) that lets a tree tell a duplicate
delivery from a fresh one *before* it commits a ledger entry (CLP-10-006).
Concrete nodes only name the list and the direction (BTND-07-005, CS-22-001).
"""

from typing import ClassVar, Literal

from py_trees.common import Status

from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
    reject_blank_id,
    require_latched,
)
from vultron.core.behaviors.idempotency import FlaggedRepeatGuardMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.errors import VultronWiringError

ReferenceField = Literal[
    "notes",
    "vulnerability_reports",
    "vulnerability_items",
    "case_references",
]


class CaseReferenceEditNode(DataLayerActionWithPorts, StateWriteCapable):
    """Add or remove one reference on a case list, idempotently.

    Subclasses set ``FIELD`` (the case list) and ``ATTACH`` (``True`` adds the
    reference, ``False`` removes it).  A ``case_id`` of ``None`` is a no-op
    success, for trees that run with no case context.
    """

    FIELD: ClassVar[ReferenceField]
    ATTACH: ClassVar[bool]

    def __init__(
        self,
        ref_id: str,
        case_id: str | None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.ref_id = ref_id
        self.case_id = case_id

    def update(self) -> Status:
        if self.case_id is None:
            self.logger.debug("%s: no case_id — skipping case edit", self.name)
            return Status.SUCCESS

        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)

        refs = getattr(case, self.FIELD)
        present = self.ref_id in [_as_id(r) for r in refs]
        if present == self.ATTACH:
            self.logger.info(
                "%s: '%s' already %s case '%s' %s — skipping (idempotent)",
                self.name,
                self.ref_id,
                "in" if self.ATTACH else "absent from",
                self.case_id,
                self.FIELD,
            )
            return Status.SUCCESS

        if self.ATTACH:
            refs.append(self.ref_id)
        else:
            refs[:] = [r for r in refs if _as_id(r) != self.ref_id]
        self.datalayer.save(case)
        self.logger.info(
            "%s: %s '%s' %s case '%s' %s",
            self.name,
            "attached" if self.ATTACH else "detached",
            self.ref_id,
            "to" if self.ATTACH else "from",
            self.case_id,
            self.FIELD,
        )
        return Status.SUCCESS


class CaseReferenceEditPendingNode(
    FlaggedRepeatGuardMixin, DataLayerConditionWithPorts
):
    """Guard: the edit would change the case's list (it is not a duplicate).

    ``SUCCESS`` when attaching a reference the case lacks, or detaching one it
    holds.  ``FAILURE`` with ``is_duplicate`` set is the duplicate delivery: a
    handler reports ``SKIPPED``, with nothing committed.
    Any other ``FAILURE`` (no datalayer, unknown case) is not a duplicate and
    stays a refusal.
    """

    _REPEAT_FLAG = "is_duplicate"

    def __init__(
        self,
        ref_id: str | None,
        case_id: str | None,
        field: ReferenceField | None,
        attach: bool,
        name: str | None = None,
    ) -> None:
        """Build the guard.

        Args:
            ref_id: The reference the edit names.  ``None`` when a subclass
                reads it when the node ticks.  Never blank.
            case_id: The case the edit is on.  ``None`` as for *ref_id*.
            field: The case list the edit changes, or ``None`` when a
                subclass reads presence itself (``_present``).
            attach: ``True`` adds the reference, ``False`` removes it.
            name: Optional node name.

        Raises:
            VultronWiringError: *ref_id* or *case_id* is blank.
        """
        _name = name or self.__class__.__name__
        super().__init__(name=_name)
        self._latched_ref_id = reject_blank_id(_name, ref_id, "ref_id")
        self._latched_case_id = reject_blank_id(_name, case_id, "case_id")
        self.field = field
        self.attach = attach
        #: True only after the edit was found to be a duplicate; a missing
        #: datalayer or case also fails the node but is not a duplicate.
        self.is_duplicate = False

    @property
    def ref_id(self) -> str:
        """The reference the edit names.

        Raises:
            VultronWiringError: Read before the node latched it.
        """
        return require_latched(self.name, self._latched_ref_id, "ref_id")

    @ref_id.setter
    def ref_id(self, value: str) -> None:
        self._latched_ref_id = reject_blank_id(self.name, value, "ref_id")

    @property
    def case_id(self) -> str:
        """The case the edit is on.

        Raises:
            VultronWiringError: Read before the node latched it.
        """
        return require_latched(self.name, self._latched_case_id, "case_id")

    @case_id.setter
    def case_id(self, value: str) -> None:
        self._latched_case_id = reject_blank_id(self.name, value, "case_id")

    def _present(self, case: VulnerabilityCase) -> bool:
        """Whether *case* already lists ``ref_id`` in its ``field``.

        A subclass constructed with no ``field`` reads presence itself and
        overrides this.
        """
        if self.field is None:
            raise VultronWiringError(
                f"{self.name}: no case list to read and no _present of its own"
            )
        return self.ref_id in [_as_id(r) for r in getattr(case, self.field)]

    def update(self) -> Status:
        self.is_duplicate = False
        if (f := self._require_datalayer()) is not None:
            return f
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)

        if self._present(case) != self.attach:
            return Status.SUCCESS
        self.is_duplicate = True
        self.feedback_message = (
            f"'{self.ref_id}' is already"
            f" {'in' if self.attach else 'absent from'} case"
            f" '{self.case_id}' {self.field}"
        )
        self.logger.info("%s: %s", self.name, self.feedback_message)
        return Status.FAILURE


class AttachReportToCaseNode(CaseReferenceEditNode):
    """Attach a vulnerability report id to ``case.vulnerability_reports``."""

    FIELD: ClassVar[ReferenceField] = "vulnerability_reports"
    ATTACH: ClassVar[bool] = True

    def __init__(
        self,
        report_id: str,
        case_id: str | None,
        name: str | None = None,
    ) -> None:
        super().__init__(ref_id=report_id, case_id=case_id, name=name)
        self.report_id = report_id
