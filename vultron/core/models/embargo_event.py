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

"""Domain representation of an EmbargoEvent."""

from datetime import datetime
from typing import ClassVar, Literal

from pydantic import Field, model_validator

from vultron.core.models.base import (
    CoreObject,
    NonEmptyString,
    PropertyValueKind,
    vultron_property,
)
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.states.embargo_register import (
    ACTIVATED_REGISTER_STATUSES,
    EmbargoRegisterStatus,
)

_S = EmbargoRegisterStatus
#: The register state :meth:`EmbargoEvent.changed_terms` leaves out beside
#: what :meth:`EmbargoEvent.with_register_state` resets: the start, which the
#: embargo's activation sets (VP-05-003).
_START = "start_time"
#: The window parts of the label an unnamed embargo is given, written by
#: :meth:`EmbargoEvent._derived_name` and read back by
#: :meth:`EmbargoEvent._is_derived_label`.
_LABEL_START = "start: "
_LABEL_END = "end: "


class EmbargoEvent(CoreObject):
    """Domain representation of an EmbargoEvent.

    Canonical core type for the Vultron ``EmbargoEvent`` object.
    ``type_`` is ``"EmbargoEvent"`` to match the wire vocabulary key, enabling
    proper DataLayer round-trips via ``dl.read()`` and ``dl.list_objects()``,
    and to auto-register this class in :data:`CORE_VOCABULARY`.

    Beyond its terms, an embargo stores its own state (ADR-0202): its
    ``status`` in its case's register (an
    :class:`~vultron.core.states.embargo_register.EmbargoRegisterStatus`;
    every embargo starts ``PROPOSED``), the embargo an activated revision ``replaces``,
    how it ended once ``TERMINATED`` (``termination``), and its
    ``start_time``, which its activation sets to the moment it was accepted
    (VP-05-003).  A case's ``embargo_register`` is its ordered list of
    embargoes, and only a register step
    (:func:`~vultron.core.models.embargo_register.apply_register_step`)
    changes these fields once the embargo is registered.

    A Vultron extension type and a subtype of AS2 ``Event`` (ADR-0201): its
    AS2 dump writes ``"type": ["EmbargoEvent", "Event"]`` (VM-03-005), so a
    generic AS2 reader sees an event, and a receiver reads the list back as
    this class (VM-03-006).
    """

    _as2_core_supertype_term: ClassVar[str | None] = "Event"

    # Every author states it (ADR-0176), and a receiver refuses a received
    # one without it (CLP-15-011).
    published: datetime

    type_: Literal["EmbargoEvent"] = Field(
        default="EmbargoEvent",
        validation_alias="type",
        serialization_alias="type",
    )
    # Optional: a received embargo carries the sender's start, which may be
    # absent (ISSUE-3257).  Register state, not a term: a proposal's start is
    # the instant it was written, and its activation sets it to the moment
    # the embargo was accepted (VP-05-003).  Nothing decides on it —
    # ``end_time`` is the time embargo decisions read, and it is required
    # with no default: the only fallback duration in the system is the
    # protocol default resolved at case creation (EP-04-019, EP-04-023,
    # #3404), so every construction site states the end it means.  Both
    # fields are read as UTC by ``CoreObject`` (#3784).
    start_time: datetime | None  # pyright: ignore[reportGeneralTypeIssues]
    end_time: datetime  # pyright: ignore[reportGeneralTypeIssues]
    context: NonEmptyString  # pyright: ignore[reportGeneralTypeIssues]
    status: EmbargoRegisterStatus = Field(
        default=_S.PROPOSED,
        json_schema_extra=vultron_property(
            (
                "The status of an embargo in its case's embargo register, "
                "such as PROPOSED, ACTIVE or TERMINATED"
            ),
            PropertyValueKind.PLAIN,
        ),
    )
    replaces: NonEmptyString | None = Field(
        default=None,
        json_schema_extra=vultron_property(
            "The id of the embargo that an activated revision replaced",
            PropertyValueKind.IRI,
        ),
    )
    termination: EmbargoTermination | None = Field(
        default=None,
        json_schema_extra=vultron_property(
            (
                "How a terminated embargo ended: its cause, END_TIME_REACHED "
                "included, the act that caused it when known, and a reason"
            ),
            PropertyValueKind.PLAIN,
        ),
    )

    def with_register_state(
        self,
        status: EmbargoRegisterStatus = _S.PROPOSED,
        *,
        replaces: str | None = None,
        termination: EmbargoTermination | None = None,
        start_time: datetime | None = None,
    ) -> EmbargoEvent:
        """Return this embargo holding the register state given, terms kept.

        With no arguments, the embargo's terms alone, its start kept.  A
        *start_time* is the instant an activation put the embargo in force
        (VP-05-003); ``None`` keeps the start the embargo holds.  The copy
        goes through validation, so a state no embargo may hold is refused
        (ADR-0202).
        """
        return type(self).model_validate(
            {
                **self.model_dump(),
                "status": status,
                "replaces": replaces,
                "termination": termination,
                "start_time": (
                    self.start_time if start_time is None else start_time
                ),
            }
        )

    def changed_terms(self, held: EmbargoEvent) -> tuple[str, ...]:
        """The terms this carried embargo changes on *held*, the record held.

        The one comparison of an embargo's terms, its register state aside
        (``status``, ``replaces``, ``termination``, and ``start_time``, which
        its activation sets to the moment it was accepted, VP-05-003): the
        receiver decides the register step from its own register
        (ADR-0202).  The Case Owner's ``Update`` of an embargo changes only
        its register state, as its terms change only by a revision proposal
        (ADR-0199); a proposal reusing a held id must hold the held terms
        (EMB-18-015).  Returns the names of the terms that differ, sorted:
        empty when none does.
        """
        mine, theirs = self._terms(), held._terms()
        return tuple(
            sorted(
                name
                for name in mine.keys() | theirs.keys()
                if mine.get(name) != theirs.get(name)
            )
        )

    def with_subject(self, subject_id: str) -> EmbargoEvent:
        """Return this embargo re-scoped to *subject_id*, identity kept.

        The rewrite EP-04-017 prescribes at case creation: the Reporter's
        proposed terms name the report until a case exists, then the case.
        Everything else — id, times, the sender's name — is carried as it was,
        and the copy goes through validation rather than around it.
        """
        # Field-name spelling on purpose: core never produces the wire shape
        # itself (ARCH-20-001), and ``populate_by_name`` accepts this dump.
        data = {**self.model_dump(), "context": subject_id}
        if self.name == self._derived_name():
            # The label ``_set_name`` derived for the old subject is not a name
            # the sender chose; drop it so the copy is labelled by the new one.
            data.pop("name")
        return type(self).model_validate(data)

    def _terms(self) -> dict[str, object]:
        """This embargo's terms as :meth:`changed_terms` compares them.

        Its register state aside, and its ``name`` too when that is only the
        label :meth:`_set_name` derived: an unnamed embargo's label embeds
        its start, so comparing it would compare the start after all.
        """
        terms = self.with_register_state().model_dump(exclude={_START})
        if self._is_derived_label():
            terms.pop("name", None)
        return terms

    def _is_derived_label(self) -> bool:
        """Whether ``name`` has the form of a label :meth:`_set_name` derives.

        The label names the window the embargo held when it was labelled:
        its activation then sets the start (VP-05-003), and a copy carrying
        another end keeps the held label, so a label for this subject with
        any window is still not a name a sender chose.
        """
        lead = self._label_lead()
        if self.name is None or not self.name.startswith(lead):
            return False
        window = self.name[len(lead) :]
        start, sep, end = window.partition(f" {_LABEL_END}")
        if sep:
            times = [start.removeprefix(_LABEL_START), end]
            if not start.startswith(_LABEL_START):
                return False
        else:
            times = [window.removeprefix(_LABEL_END)]
            if not window.startswith(_LABEL_END):
                return False
        try:
            for time in times:
                datetime.fromisoformat(time)
        except ValueError:
            return False
        return True

    def _label_lead(self) -> str:
        """The subject part of a derived label, before its window."""
        return f"Embargo for {self.context} "

    def _derived_name(self) -> str:
        """The label ``_set_name`` gives an unnamed embargo: subject and window."""
        window: list[str] = []
        if self.start_time:
            window.append(f"{_LABEL_START}{self.start_time.isoformat()}")
        window.append(f"{_LABEL_END}{self.end_time.isoformat()}")
        return self._label_lead() + " ".join(window)

    @model_validator(mode="after")
    def _status_fields_agree(self) -> EmbargoEvent:
        """Refuse a ``replaces`` or ``termination`` the status cannot carry."""
        problems: list[str] = []
        if (self.termination is None) == (self.status == _S.TERMINATED):
            problems.append(
                "a termination is required on a TERMINATED embargo and"
                " refused otherwise"
            )
        if (
            self.replaces is not None
            and self.status not in ACTIVATED_REGISTER_STATUSES
        ):
            problems.append(
                f"replaces is set on a {self.status} embargo, which was never"
                " activated"
            )
        if self.replaces is not None and self.replaces == self.id_:
            problems.append("an embargo cannot replace itself")
        if problems:
            raise ValueError(f"Embargo '{self.id_}': " + "; ".join(problems))
        return self

    @model_validator(mode="after")
    def _set_name(self) -> EmbargoEvent:
        """Label the embargo by its case and window when it carries no name.

        The derivation the deleted ``as_EmbargoEvent.set_name`` performed,
        relocated here because this class is now its own wire class (ARCH-25-003,
        ADR-0099).  Activity labels compose the object's name, and the name
        reaches peers in the ledger payload snapshot, so dropping it changed the
        wire.  A name the object already carries is kept: it is the sender's.
        """
        if self.name is not None:
            return self
        object.__setattr__(self, "name", self._derived_name())
        return self
