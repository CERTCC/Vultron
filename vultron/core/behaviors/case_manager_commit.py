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

"""The CASE_MANAGER's own act, built by a factory and committed from its blob.

Every change the CASE_MANAGER makes to the case file, and every decision it
takes from local policy or the clock, is committed as its own entry
(CLP-07-013).  The entry's ``payloadSnapshot`` is the activity the
trigger-activity factory builds and seals, verbatim (VM-08-003): never a
snapshot dict assembled in core, which would record an activity nobody sent.

:class:`_CaseManagerActivityBase` is the one frame for that: build the
activity as the executing actor, queue it when it has an audience, and
commit the sealed blob.  A sent activity is committed after it is queued,
because a ledger entry records a completed act (ADR-0119), and the build, the
queue write and the commits are one transaction, so the activity is not
delivered before its entry commits and a failed commit queues nothing
(OX-03-002, ADR-0146).  An act every
replica learns from the entry alone is addressed to nobody and only
committed, as soon as it is decided; the ledger fan-out is its delivery.  The
CASE_MANAGER's own notes (``note/case_manager_note.py``) commit through
:class:`_ComposedCaseManagerActivityBase`, which holds the commit subtree as
its child (BT-25-001); the embargo decisions
(``embargo/nodes/manager_commit.py``), which commit several entries in one
act, through :class:`_CommitCaseManagerActivityBase` until #6552.

Like the relay node, it catches nothing: a missing factory, a failed factory
call or a failed commit is not a protocol refusal, so the exception escapes to
``BTBridge`` and the handler raises (BT-14-001, ARCH-15-001).
"""

from collections.abc import Callable
from typing import cast

from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.helpers import (
    TRIGGER_FACTORY_UNAVAILABLE,
)
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.run_cause import declare_cause
from vultron.core.behaviors.sync.commit_tree import (
    ComposesLedgerCommit,
    commit_emitted_activity,
)
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.errors import VultronWiringError


class _CaseManagerActivityBase(_EmitSingleActivityBase):
    """Build one activity the CASE_MANAGER decides on; the commit is a subclass's.

    The frame both commit paths share: the ports, the build, and the
    bookkeeping once the act is recorded.  The activity is addressed to
    nobody and only committed: one decision is one activity, and every
    replica learns it from the ledger entry's fan-out, one
    ``Add(CaseLedgerEntry)`` to each (ADR-0232).  Addressing it to the
    participants would put them all in one ``to``, which the outbox seal
    refuses (OX-08-005).  It catches nothing (see the module docstring).

    - :class:`_ComposedCaseManagerActivityBase` commits the act's one entry
      through the commit subtree it holds as its child (BT-25-001).
    - :class:`_CommitCaseManagerActivityBase` runs the commit nested, for
      the embargo decisions that commit several entries in one act, until
      #6552 makes those a work-list loop.

    The case the act is about is read from ``/case_id`` (BTND-01-008),
    through :meth:`_act_case_id`; a tree that names it at build time seeds
    the port with
    :func:`~vultron.core.behaviors.case_id_scope.with_case_id`.
    """

    #: Whether the commit refuses a gapped local ledger prefix
    #: (SYNC-10-001/002); see :class:`~vultron.core.behaviors.sync
    #: .ledger_entry_input.LedgerEntryToCommit`.
    _CHECK_LEDGER_FRESHNESS: bool = True

    INPUT_PORTS: dict[str, PortInformation] = {
        **_EmitSingleActivityBase.INPUT_PORTS,
        **act_key_ports(CASE_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(CASE_ID),
        }

    def __init__(
        self,
        semantic_type: str,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._case_id: str | None = None
        self._semantic_type = semantic_type
        #: The ids of the activities the last :meth:`update` committed.
        self.committed_activity_ids: list[str] = []

    def _build(self, to: list[str] | None) -> tuple[str, str]:
        """Return ``(activity_id, sealed_blob)`` for an activity sent *to*.

        The base always passes ``None``: the decision is addressed to
        nobody.  The parameter is the builder's, shared with the trigger
        arm that sends a participant's ask to the CASE_MANAGER alone.
        """
        raise NotImplementedError

    def initialise(self) -> None:
        super().initialise()
        # Kept on the node: a subclass with no case to act on (a lenient
        # diagnostic) reads its absence and commits nothing.
        self._case_id = optional_act_value(self, CASE_ID, str)

    def _act_case_id(self) -> str:
        """The case the act is about, read from ``/case_id`` (BTND-01-008).

        Raises:
            VultronWiringError: Nothing seeded or published ``/case_id`` for
                this node (BT-25-008).
        """
        if self._case_id is not None:
            return self._case_id
        return act_value(self, CASE_ID, str)

    def _ledger_object_id(self, activity_id: str) -> str:
        """The entry's ``log_object_id``: the activity itself, by default."""
        return activity_id

    def _build_act(self) -> tuple[str, str] | Status:
        """Build the act's activity; ``(activity_id, blob)``, or a failure.

        Raises:
            VultronWiringError: the run carries no trigger-activity factory.
        """
        case_id = self._act_case_id()
        if self.trigger_activity_factory is None:
            # A composition fault, not a refusal: a FAILURE here can be read
            # by an enclosing Selector as a guard that did not pass (the
            # owner-close arm, CM-23-002), so it raises (ARCH-15-001).
            raise VultronWiringError(
                f"{self.name}: {TRIGGER_FACTORY_UNAVAILABLE} to build the"
                f" '{self._semantic_type}' activity of case '{case_id}'"
            )
        _case, failure = self._require_case(case_id)
        if failure is not None:
            # Regime 1 (ADR-0087).  A FAILURE, unlike the missing factory
            # above: every arm that composes this node has already read the
            # case (the owner-close arm through its Case Owner guard), so a
            # case missing here cannot pass for a guard that did not pass.
            return failure
        # One decision is one activity, addressed to nobody (ADR-0232).
        return self._build(None)

    def _finish_act(self, activity_id: str) -> Status:
        """Report the act whose activity *activity_id* is now recorded."""
        self.committed_activity_ids = [activity_id]
        # The nodes after this one follow the act it committed, so each names
        # it as its immediate cause (RF-08-005).
        declare_cause(cast(str, self.actor_id), activity_id)
        self.feedback_message = (
            f"CASE_MANAGER committed '{self._semantic_type}' entry for"
            f" {activity_id!r} on case '{self._act_case_id()}'"
        )
        self.logger.info("%s: %s", self.name, self.feedback_message)
        return Status.SUCCESS


class _ComposedCaseManagerActivityBase(
    ComposesLedgerCommit, _CaseManagerActivityBase
):
    """Build → commit one activity the CASE_MANAGER decides on, in the act's tree.

    The commit is the node's child (:class:`ComposesLedgerCommit`): the
    build and the commit run in one transaction, a commit the ledger
    refuses raises :class:`~vultron.errors.VultronLedgerCommitRefusedError`
    and rolls back everything the act wrote, and a crash in the commit is
    the act's internal error (ADR-0146, BT-25-001).  A subclass that writes
    once its entry commits overrides :meth:`_recorded`.
    """

    def __init__(
        self,
        semantic_type: str,
        name: str | None = None,
    ) -> None:
        super().__init__(semantic_type, name=name)
        self._committing: str | None = None

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        built = self._build_act()
        if isinstance(built, Status):
            return built
        activity_id, blob = built
        self._publish_sent_activity(
            case_id=self._act_case_id(),
            activity_id=self._ledger_object_id(activity_id),
            activity_blob=blob,
            semantic_type=self._semantic_type,
            check_freshness=self._CHECK_LEDGER_FRESHNESS,
        )
        self._committing = activity_id
        return Status.SUCCESS

    def _recorded(self, activity_id: str) -> None:
        """Write what follows the act's committed entry; default: nothing."""

    def _after_commit(self) -> Status:
        activity_id = cast(str, self._committing)
        self._recorded(activity_id)
        return self._finish_act(activity_id)


class _CommitCaseManagerActivityBase(_CaseManagerActivityBase):
    """Build → commit one activity the CASE_MANAGER decides on, nested.

    For the embargo decisions that commit the act's entry and the entries
    that follow it in one act (:meth:`_record`); #6552 converts them to the
    commit subtree under a work-list loop.  The whole act, from the build
    through :meth:`_record`, runs in one transaction (:meth:`_one_act`): a
    commit that fails rolls back everything else the act wrote (ADR-0146).
    Unlike the base's ``update()``, this one catches nothing (see the module
    docstring).
    """

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        # The build stores the activity, so it joins the act's transaction
        # with the queue write and the commits (ADR-0146).
        with self._one_act():
            return self._update_in_act()

    def _update_in_act(self) -> Status:
        """Build, queue and record the act; run inside :meth:`_one_act`."""
        built = self._build_act()
        if isinstance(built, Status):
            return built
        activity_id, blob = built
        actor_id = cast(str, self.actor_id)
        dl = cast(CaseOutboxPersistence, self.datalayer)

        def _send_and_commit() -> None:
            # A failed commit propagates and the act rolls back (BT-14-001).
            # A nested commit inherits the outer execution's ``/sync_port``,
            # so the entry is announced to every participant replica
            # (SYNC-02-001, SYNC-02-003).
            commit_emitted_activity(
                datalayer=dl,
                actor_id=actor_id,
                case_id=self._act_case_id(),
                activity_id=self._ledger_object_id(activity_id),
                activity_blob=blob,
                semantic_type=self._semantic_type,
                check_freshness=self._CHECK_LEDGER_FRESHNESS,
            )

        self._record(activity_id, _send_and_commit)
        return self._finish_act(activity_id)

    def _record(
        self, activity_id: str, send_and_commit: Callable[[], None]
    ) -> None:
        """Send and commit the built activity *activity_id*.

        A subclass that commits more entries after the act's own, and applies
        them, overrides this; *send_and_commit* is the act's own commit, and
        raises when it fails.
        """
        send_and_commit()


__all__ = [
    "_CaseManagerActivityBase",
    "_CommitCaseManagerActivityBase",
    "_ComposedCaseManagerActivityBase",
]
