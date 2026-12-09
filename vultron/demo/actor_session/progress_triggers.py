"""Note, embargo, publication-milestone, leave and sync trigger verbs."""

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

import re
from datetime import datetime
from typing import Any, cast

from vultron.core.models._helpers import authored_times
from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.core.models.public_state_basis import (
    MadePublicBy,
    PublicStateBasis,
)
from vultron.demo import wall_clock
from vultron.demo.actor_session.binding import SessionBinding
from vultron.demo.actor_session.results import (
    WireActivityResult,
    WireNoteResult,
    WireSyncLogEntryResult,
    WireTriggerResult,
)
from vultron.wire.as2.vocab.objects.case_reference import as_CaseReference


def own_publication_basis(
    actor_id: str, case_id: str, at: datetime
) -> PublicStateBasis:
    """The basis of a demo actor's own publication of *case_id*'s vul.

    The actor made it public itself (SDO-03-012), and links its advisory as
    the evidence (RSH-07-008), tagged ``related``: the demo does not know
    which kind of advisory its actor writes (ADR-0228).  The advisory sits
    under the actor's own id, named for the last segment of *case_id* (an
    ``https`` path or a ``urn:uuid``), so a second notice from the actor
    links the same one.  *at* is the act's instant (ADR-0176).
    """
    case_tail = re.split(r"[/:]", case_id.rstrip("/"))[-1]
    return PublicStateBasis(
        signal=ThreatSignal.P,
        made_public_by=MadePublicBy.SENDER,
        summary="We published an advisory for the vulnerability.",
        evidence=[
            as_CaseReference(
                url=CaseReferenceLink(
                    href=f"{actor_id.rstrip('/')}/advisories/{case_tail}",
                    rel=[CVE_REFERENCE_TAG_RELS["related"]],
                ),
                name="Public advisory",
                visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
                **authored_times(at),
            )
        ],
    )


class ProgressTriggers(SessionBinding):
    """Trigger verbs that move a bound case's work forward."""

    # -- demo-only triggers (path_prefix="demo") -------------------------

    def add_note_to_case(
        self,
        *,
        note_name: str,
        note_content: str,
        in_reply_to: str | None = None,
    ) -> WireNoteResult:
        """Attach a note to the bound case (add-note-to-case)."""
        body: dict[str, Any] = {
            "case_id": self._require_case_id(),
            "note_name": note_name,
            "note_content": note_content,
        }
        if in_reply_to is not None:
            body["in_reply_to"] = in_reply_to
        return cast(
            WireNoteResult,
            self._post(
                "add-note-to-case",
                body,
                path_prefix="demo",
                result_cls=WireNoteResult,
            ),
        )

    # -- embargo triggers ------------------------------------------------

    def propose_embargo(
        self, *, end_time: datetime, note: str | None = None
    ) -> WireActivityResult:
        """Propose an embargo ending at *end_time* (propose-embargo).

        The result is the proposer's own ``Invite(EmbargoEvent)`` to the
        CASE_MANAGER, which relays it to the other participants (EP-09-002);
        the embargo's id is the Invite's ``object``.
        """
        return self._embargo_proposal("propose-embargo", end_time, note)

    def propose_embargo_revision(
        self, *, end_time: datetime, note: str | None = None
    ) -> WireActivityResult:
        """Propose revised terms ending at *end_time* (propose-embargo-revision).

        Valid only while an embargo is in force (``EM.ACTIVE`` or
        ``EM.REVISE``); the result is shaped as :meth:`propose_embargo`'s.
        """
        return self._embargo_proposal(
            "propose-embargo-revision", end_time, note
        )

    def _embargo_proposal(
        self, behavior: str, end_time: datetime, note: str | None
    ) -> WireActivityResult:
        """Post an embargo proposal *behavior* and type the emitted Invite."""
        body: dict[str, Any] = {
            "case_id": self._require_case_id(),
            "end_time": end_time.isoformat(),
        }
        if note is not None:
            body["note"] = note
        return cast(
            WireActivityResult,
            self._post(behavior, body, result_cls=WireActivityResult),
        )

    def accept_embargo(
        self, *, proposal_id: str | None = None
    ) -> WireTriggerResult:
        """Accept an open embargo proposal on the bound case (accept-embargo).

        *proposal_id* names the proposal; omitted, the earliest-expiring open
        proposal is answered (EP-08-002).
        """
        body: dict[str, Any] = {"case_id": self._require_case_id()}
        if proposal_id is not None:
            body["proposal_id"] = proposal_id
        return self._post("accept-embargo", body)

    def terminate_embargo(self) -> WireTriggerResult:
        """Announce the end of the bound case's active embargo (terminate-embargo)."""
        return self._post(
            "terminate-embargo", {"case_id": self._require_case_id()}
        )

    def notify_fix_ready(self) -> WireTriggerResult:
        """Self-report fix ready (CS.VFd) for the bound case (notify-fix-ready)."""
        return self._post(
            "notify-fix-ready",
            {"case_id": self._require_case_id()},
            path_prefix="demo",
        )

    def notify_fix_deployed(self) -> WireTriggerResult:
        """Self-report fix deployed (CS.VFD) for the bound case (notify-fix-deployed)."""
        return self._post(
            "notify-fix-deployed",
            {"case_id": self._require_case_id()},
            path_prefix="demo",
        )

    def notify_published(
        self, *, public_state_basis: list[PublicStateBasis] | None = None
    ) -> WireTriggerResult:
        """Self-report public disclosure for the bound case (notify-published).

        *public_state_basis* says why, linking the claim's evidence
        (RSH-07-008); ``[]`` states none, which a CASE_MANAGER records but
        does not adopt from a non-owner (RSH-07-010).  Omitted, the actor
        states its own publication (:func:`own_publication_basis`).
        """
        case_id = self._require_case_id()
        bases = (
            public_state_basis
            if public_state_basis is not None
            else [
                own_publication_basis(
                    str(self.actor.id_), case_id, wall_clock.now()
                )
            ]
        )
        return self._post(
            "notify-published",
            {
                "case_id": case_id,
                "public_state_basis": [
                    basis.model_dump(
                        mode="json", by_alias=True, exclude_none=True
                    )
                    for basis in bases
                ],
            },
            path_prefix="demo",
        )

    def leave_case(self) -> WireTriggerResult:
        """Send Leave(VulnerabilityCase) for the bound case (leave-case, TRIG-13-001)."""
        return self._post("leave-case", {"case_id": self._require_case_id()})

    def sync_log_entry(self, *, object_id: str) -> WireSyncLogEntryResult:
        """Commit and fan out a canonical ledger entry (sync-log-entry).

        The entry's semantic type is the registry's label for its
        ``Announce(VulnerabilityCase)`` payload (ADR-0140), never the
        caller's.
        """
        return cast(
            WireSyncLogEntryResult,
            self._post(
                "sync-log-entry",
                {
                    "case_id": self._require_case_id(),
                    "object_id": object_id,
                },
                path_prefix="demo",
                result_cls=WireSyncLogEntryResult,
            ),
        )
