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

"""Nodes that announce a CASE_MANAGER's case update to the participants."""

from __future__ import annotations

from py_trees.common import Status

from vultron.core.behaviors.case.update_support import find_excluded_actor_ids
from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.helpers.emit import _EmitToEachRecipientBase
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.participants.recipients import case_content_recipients

#: The kind label of the derived case-copy ``Announce`` id (ID-04-004).
CASE_UPDATE_ANNOUNCE_KIND = "case-update-announce"


class CaptureCaseUpdateBroadcastExclusionsNode(DataLayerConditionWithPorts):
    """Resolve embargo-based broadcast exclusions for the case update."""

    def __init__(self, case_id: str, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.case_id = case_id

    OUTPUT_PORTS: dict[str, PortInformation] = {
        "excluded_actor_ids": PortInformation(data_type=object, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"excluded_actor_ids": "/excluded_actor_ids"}

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None

        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1: case must exist (ADR-0087)

        self._set_output(
            "excluded_actor_ids", find_excluded_actor_ids(case, self.datalayer)
        )
        return Status.SUCCESS


class BroadcastCaseUpdateNode(
    ReceivedRequestInputMixin, _EmitToEachRecipientBase
):
    """Send the updated case to each eligible participant (CM-06-001).

    MUST be wrapped in a ``CheckIsCaseManagerNode`` gate: only the case's
    ``CASE_MANAGER`` may announce canonical case state, and this node authors
    the ``Announce`` as the executing actor. ``create_engage_case_tree``
    places it in the factory's CASE_MANAGER-gated ``manager_effects``.  The
    ``Announce`` names the act it follows in its thread in ``inReplyTo``
    (RF-08-005, CM-24-023).

    Every message is point to point (ADR-0232): each participant the shared
    selection names (CM-10-004, CM-10-007) gets its own
    ``Announce(VulnerabilityCase)``, addressed to it alone, with an id
    derived from the act it follows and that participant
    (:meth:`announce_id`).  A case with no eligible participant sends
    nothing and succeeds.
    """

    def __init__(self, case_id: str, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.case_id = case_id
        self._case: VulnerabilityCase | None = None

    INPUT_PORTS: dict[str, PortInformation] = {
        **_EmitToEachRecipientBase.INPUT_PORTS,
        "excluded_actor_ids": PortInformation(data_type=object, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            "excluded_actor_ids": "/excluded_actor_ids",
        }

    def initialise(self) -> None:
        super().initialise()
        self.excluded_actor_ids: set = self.get_input("excluded_actor_ids")

    @staticmethod
    def announce_id(sender: str, cause: str, recipient: str) -> str:
        """The id of *sender*'s case copy caused by *cause*, to *recipient*.

        One ``Announce`` per sender, cause and participant (ID-04-004): a
        re-run of the act rebuilds the same copy for each, so the outbox
        queues each once (OX-06-002), and two CASE_MANAGERs announcing
        after one act, across a handoff, never share an id.  *cause* is
        the act the copy follows, or the act's instant when it follows none.
        That fallback is stable only across a replay of the stored act, which
        keeps its instant; every tree that runs this node today follows an
        act, so none reaches it.
        """
        return derived_activity_id(
            CASE_UPDATE_ANNOUNCE_KIND, sender, cause, recipient
        )

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1: case must exist (ADR-0087)
        self._case = case
        return super().update()

    def _recipients(self) -> list[str]:
        assert self.datalayer is not None
        assert self._case is not None
        return case_content_recipients(
            self._case, self.datalayer, excluding=self.excluded_actor_ids
        )

    def _no_recipient(self) -> list[tuple[str, str]]:
        self.logger.debug(
            "%s: no eligible participants in case '%s' — nothing to announce",
            self.name,
            self.case_id,
        )
        return []

    def _build_to(self, recipient: str) -> tuple[str, str]:
        assert self.actor_id is not None
        assert self.trigger_activity_factory is not None
        followed = self._followed_act_id()
        at = self._require_act_instant()
        cause = followed if followed is not None else at.isoformat()
        activity_id = (
            self.trigger_activity_factory.announce_vulnerability_case(
                case_id=self.case_id,
                actor=self.actor_id,
                context_id=self.case_id,
                to=[recipient],
                in_reply_to=followed,
                at=at,
                id_=self.announce_id(self.actor_id, cause, recipient),
            )
        )
        # The port returns the id alone; no captured dict on this node, so
        # the seam needs no body.
        return activity_id, ""

    def _on_success(self, activity_id: str, activity_blob: str) -> None:
        self.logger.info(
            "%s: CASE_MANAGER '%s' announced case '%s' as '%s' (CM-06-001)",
            self.name,
            self.actor_id,
            self.case_id,
            activity_id,
        )
