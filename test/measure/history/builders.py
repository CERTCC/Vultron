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

"""Hand-built case-ledger fixtures for the shapes no committed recording holds.

Each builder writes the camelCase wire spelling a CASE_MANAGER's ledger dump
uses, with only the fields the event history reads.  ``Ledger`` numbers its
entries and gives each a one-second-apart commit stamp.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vultron.core.models.case_reference import CVE_REFERENCE_TAG_RELS
from vultron.measure.history import CaseEventHistory, case_event_history
from vultron.measure.ledger import (
    CaseLedger,
    LedgerFile,
    LedgerRow,
    case_ledgers_from_files,
)

CASE = "urn:uuid:case-1"
CM = "https://example.org/actors/case-manager"
OWNER = "https://example.org/actors/owner"
REPORTER = "https://example.org/actors/reporter"
VENDOR = "https://example.org/actors/vendor"
VENDOR_2 = "https://example.org/actors/vendor-2"
DEPLOYER = "https://example.org/actors/deployer"
INVITEE = "https://example.org/actors/invitee"
EMBARGO = "urn:uuid:embargo-1"
EMBARGO_2 = "urn:uuid:embargo-2"
EMBARGO_3 = "urn:uuid:embargo-3"

#: The default embargo's end time on every hand-built ledger.
EMBARGO_END = "2026-01-04T00:00:00+00:00"


def stamp(second: int) -> str:
    """An ISO 8601 time *second* seconds into the fixture day."""
    minutes, seconds = divmod(second, 60)
    return f"2026-01-01T00:{minutes:02d}:{seconds:02d}+00:00"


def status(
    status_id: str,
    actor: str,
    rm: str,
    *,
    vf: str | None = None,
    d: str | None = None,
    roles: tuple[str, ...] = (),
    case_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A ``ParticipantStatus`` for *actor*."""
    out: dict[str, Any] = {
        "id": status_id,
        "type": "ParticipantStatus",
        "attributedTo": actor,
        "rmState": rm,
        "cvdRole": list(roles),
    }
    if vf is not None:
        out["vfState"] = vf
    if d is not None:
        out["dState"] = d
    if case_status is not None:
        out["caseStatus"] = case_status
    return out


def participant(
    actor: str,
    statuses: list[dict[str, Any]],
    *,
    roles: tuple[str, ...] = (),
    joined: bool = True,
    consents: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A ``CaseParticipant`` record for *actor*."""
    return {
        "id": f"{actor}#participant",
        "type": "CaseParticipant",
        "attributedTo": actor,
        "caseRoles": [r.lower() for r in roles],
        "participantStatuses": statuses,
        "embargoConsents": consents or [],
        "joined": joined,
    }


def consent(
    actor: str,
    state: str,
    embargo_id: str = EMBARGO,
    *,
    rsvp_deadline: str | None = None,
) -> dict[str, Any]:
    """An ``EmbargoConsent`` row of *actor* for *embargo_id*."""
    row: dict[str, Any] = {
        "id": f"{actor}#consent#{embargo_id}",
        "type": "EmbargoConsent",
        "attributedTo": actor,
        "embargoId": embargo_id,
        "state": state,
    }
    if rsvp_deadline is not None:
        row["rsvpDeadline"] = rsvp_deadline
    return row


def case_status(
    status_id: str,
    pxa: str,
    em: str = "ACTIVE",
    *,
    bases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A ``CaseStatus`` with public state *pxa*, stating *bases* when given
    (SDO-03-011)."""
    out: dict[str, Any] = {
        "id": status_id,
        "type": "CaseStatus",
        "attributedTo": CM,
        "emState": em,
        "pxaState": pxa,
    }
    if bases is not None:
        out["publicStateBasis"] = bases
    return out


def basis(
    signal: str,
    made_public_by: str | None = None,
    *,
    participant: str | None = None,
    how: str | None = None,
    evidence: tuple[str, ...] = (),
) -> dict[str, Any]:
    """A ``publicStateBasis`` item as a ledger carries it: *signal*, its
    "who", the participant it names, its "how", and an evidence reference
    for each link in *evidence*."""
    out: dict[str, Any] = {"signal": signal}
    if made_public_by is not None:
        out["madePublicBy"] = made_public_by
    if participant is not None:
        out["participant"] = participant
    if how is not None:
        out["madePublicHow"] = how
    if evidence:
        out["evidence"] = [
            {
                "id": f"urn:uuid:evidence-{href}",
                "type": "CaseReference",
                "url": {"type": "Link", "href": href, "rel": ["related"]},
                "visibility": "public_not_disclosing",
                "published": stamp(0),
                "updated": stamp(0),
            }
            for href in evidence
        ]
    return out


def embargo(
    embargo_id: str = EMBARGO, end_time: str = EMBARGO_END
) -> dict[str, Any]:
    """An ``EmbargoEvent``."""
    return {
        "id": embargo_id,
        "type": "EmbargoEvent",
        "startTime": stamp(0),
        "endTime": end_time,
    }


_OTHER = {"kind": "OTHER"}
_NO_CAUSE = object()


def ended_embargo(
    embargo_id: str = EMBARGO,
    cause: object = _NO_CAUSE,
    end_time: str = EMBARGO_END,
) -> dict[str, Any]:
    """An ``EmbargoEvent`` as the ``Update`` ending it carries it: status
    ``TERMINATED`` and its termination naming *cause* (ADR-0203).  With no
    *cause* the termination names none; with ``None`` there is no
    termination at all."""
    ended: dict[str, Any] = {
        **embargo(embargo_id, end_time),
        "status": "TERMINATED",
    }
    if cause is None:
        return ended
    ended["termination"] = {} if cause is _NO_CAUSE else {"cause": cause}
    return ended


@dataclass
class Ledger:
    """A case ledger built one entry at a time, in log-index order."""

    entries: list[dict[str, Any]] = field(default_factory=list)

    def add(
        self,
        semantic_type: str,
        activity: str,
        actor: str,
        obj: object = None,
        *,
        claimed: str | bool | None = True,
        **activity_fields: Any,
    ) -> int:
        """Append an entry; return its log index.

        *claimed* is the activity's ``published``: ``True`` for half a second
        before the commit stamp, ``None`` or ``False`` to leave it out.
        """
        index = len(self.entries)
        payload: dict[str, Any] = {
            "id": f"urn:uuid:activity-{index}",
            "type": activity,
            "actor": actor,
            **activity_fields,
        }
        if obj is not None:
            payload["object"] = obj
        if claimed is True:
            payload["published"] = stamp(index * 2)
        elif isinstance(claimed, str):
            payload["published"] = claimed
        self.entries.append(
            {
                "type": "CaseLedgerEntry",
                "context": CASE,
                "logIndex": index,
                "entryHash": f"hash-{index}",
                "semanticType": semantic_type,
                "published": stamp(index * 2 + 1),
                "payloadSnapshot": payload,
            }
        )
        return index

    def genesis(
        self,
        participants: list[dict[str, Any]],
        *,
        pxa: str = "pxa",
        with_embargo: bool = True,
    ) -> int:
        """The CASE_MANAGER's ``Create(VulnerabilityCase)``."""
        case: dict[str, Any] = {
            "id": CASE,
            "type": "VulnerabilityCase",
            "caseParticipants": participants,
            "caseStatuses": [case_status("cs-genesis", pxa)],
            "embargoRegister": (
                [{**embargo(), "status": "ACTIVE"}] if with_embargo else []
            ),
        }
        return self.add("create_case", "Create", CM, case)

    def standard_genesis(self) -> int:
        """A genesis seating the CASE_MANAGER at R, V and A, the Case Owner
        at R and the reporter at A, all three signatories of the default
        embargo (CM-14-009, CM-14-012)."""
        return self.genesis(
            [
                participant(
                    CM,
                    [
                        status("cm-r", CM, "RECEIVED"),
                        status("cm-v", CM, "VALID"),
                        status("cm-a", CM, "ACCEPTED"),
                    ],
                    roles=("CASE_MANAGER",),
                    consents=[consent(CM, "AGREED")],
                ),
                participant(
                    OWNER,
                    [status("owner-r", OWNER, "RECEIVED")],
                    roles=("CASE_OWNER",),
                    consents=[consent(OWNER, "AGREED")],
                ),
                participant(
                    REPORTER,
                    [status("reporter-a", REPORTER, "ACCEPTED")],
                    roles=("REPORTER",),
                    consents=[consent(REPORTER, "AGREED")],
                ),
            ]
        )

    def add_status(self, actor: str, new_status: dict[str, Any]) -> int:
        """An ``Add(ParticipantStatus)`` entry by *actor*."""
        return self.add(
            "add_participant_status_to_participant", "Add", actor, new_status
        )

    def seat(self, record: dict[str, Any]) -> int:
        """The CASE_MANAGER's ``Add(CaseParticipant, target=<case>)``."""
        return self.add(
            "add_case_participant_to_case", "Add", CM, record, target=CASE
        )

    def stub_invite(self, invitee: str) -> dict[str, Any]:
        """A stub ``Invite`` of *invitee*, naming the default embargo."""
        return {
            "id": f"urn:uuid:invite-{invitee}",
            "type": "Invite",
            "actor": CM,
            "object": {
                "id": CASE,
                "type": "VulnerabilityCase",
                "preview": {
                    "id": f"urn:uuid:preview-{invitee}",
                    "type": "CasePreview",
                    "attributedTo": "https://example.org/actors/vendor",
                    "summary": "A case to join",
                    "embargoRegister": [{**embargo(), "status": "ACTIVE"}],
                },
            },
            "target": {"id": invitee, "type": "Organization"},
        }

    def invite(self, actor: str, embargo_id: str, rsvp_deadline: str) -> int:
        """The CASE_MANAGER's ``Update(EmbargoConsent)`` inviting *actor*."""
        return self.add(
            "update_embargo_consent",
            "Update",
            CM,
            consent(actor, "INVITED", embargo_id, rsvp_deadline=rsvp_deadline),
        )

    def time_out(self, actor: str, embargo_id: str) -> int:
        """The CASE_MANAGER's ``Update(EmbargoConsent)`` timing *actor* out."""
        return self.add(
            "update_embargo_consent",
            "Update",
            CM,
            consent(actor, "TIMED_OUT", embargo_id),
        )

    def answer(self, actor: str, embargo_id: str, *, accept: bool) -> int:
        """*actor*'s ``Accept`` or ``Reject`` of an embargo Invite."""
        verb = "accept" if accept else "reject"
        return self.add(
            f"{verb}_invite_to_embargo_on_case",
            verb.capitalize(),
            actor,
            {
                "id": f"urn:uuid:invite-{embargo_id}",
                "type": "Invite",
                "object": embargo(embargo_id),
            },
        )

    def leave(self, actor: str) -> int:
        """*actor*'s ``Leave(VulnerabilityCase)``."""
        return self.add(
            "close_case",
            "Leave",
            actor,
            {"id": CASE, "type": "VulnerabilityCase"},
        )

    def history(self) -> CaseEventHistory:
        """The event history of the entries so far."""
        return case_event_history(self.case_ledger())

    def case_ledger(self) -> CaseLedger:
        """The entries so far, as the case ledger a measure reads."""
        path = Path("hand-built.jsonl")
        ledger_file = LedgerFile(
            path=path,
            rows=[
                LedgerRow(path=path, line=i + 1, data=e)
                for i, e in enumerate(self.entries)
            ],
        )
        read = case_ledgers_from_files([ledger_file])
        return read.cases[CASE]

    def write_reader_file(self, path: Path) -> None:
        """Write the entries to *path* as a ledger file the Vultron case
        reader reads.

        The builders leave out what only a case reader checks, so each row
        gains its log object id and a received time at its commit stamp.
        """
        rows = (
            json.dumps(
                {
                    **e,
                    "logObjectId": e["payloadSnapshot"]["id"],
                    "receivedAt": e["published"],
                }
            )
            for e in self.entries
        )
        path.write_text("\n".join(rows) + "\n")


def seat_vendor(
    ledger: Ledger, actor: str, vf: str, *, deployer: bool = False
) -> int:
    """Seat *actor* as a Vendor (and a Deployer when *deployer*) at *vf*."""
    roles = ("VENDOR", "DEPLOYER") if deployer else ("VENDOR",)
    return ledger.seat(
        participant(
            actor,
            [
                status(
                    f"{actor}-r",
                    actor,
                    "RECEIVED",
                    vf=vf,
                    d="d" if deployer else None,
                    roles=roles,
                )
            ],
            roles=roles,
        )
    )


def seat_unnotified_vendor(ledger: Ledger, actor: str) -> int:
    """Seat *actor* as a Vendor still at RM Start: not yet notified."""
    return ledger.seat(
        participant(
            actor, [status(f"{actor}-s", actor, "START")], roles=("VENDOR",)
        )
    )


def two_vendors_ledger() -> Ledger:
    """No embargo; a vendor with its fix ready and the report accepted, and
    a second vendor that has accepted its report and has no fix.

    Its open options include the first vendor's fix and the publication,
    which case advice judges goal by goal
    (``test/measure/advice/test_views.py``).
    """
    ledger = Ledger()
    ledger.genesis(
        [
            participant(
                OWNER,
                [status("owner-r", OWNER, "RECEIVED")],
                roles=("CASE_OWNER",),
            )
        ],
        with_embargo=False,
    )
    seat_vendor(ledger, VENDOR, "VF")
    ledger.add_status(VENDOR, status("vendor-a", VENDOR, "ACCEPTED", vf="VF"))
    seat_vendor(ledger, VENDOR_2, "Vf")
    for rm in ("VALID", "ACCEPTED"):
        ledger.add_status(
            VENDOR_2, status(f"vendor-2-{rm.lower()}", VENDOR_2, rm, vf="Vf")
        )
    return ledger


def coordinating_vendor_ledger() -> Ledger:
    """No embargo; a vendor that owns the case, with its fix ready and the
    report accepted, and a second vendor at RM Received with no fix."""
    ledger = Ledger()
    ledger.genesis(
        [
            participant(
                VENDOR,
                [
                    status(
                        "vendor-r",
                        VENDOR,
                        "RECEIVED",
                        vf="VF",
                        roles=("VENDOR",),
                    )
                ],
                roles=("VENDOR", "CASE_OWNER"),
            )
        ],
        with_embargo=False,
    )
    ledger.add_status(VENDOR, status("vendor-a", VENDOR, "ACCEPTED", vf="VF"))
    seat_vendor(ledger, VENDOR_2, "Vf")
    return ledger


def publish(
    ledger: Ledger, pxa: str, *, bases: list[dict[str, Any]] | None = None
) -> int:
    """The CASE_MANAGER adopts public state *pxa*, carrying *bases*."""
    return ledger.add(
        "add_case_status_to_case",
        "Add",
        CM,
        case_status(f"cs-{pxa}", pxa, bases=bases),
    )


def exit_embargo(
    ledger: Ledger,
    cause: object = None,
    embargo_id: str = EMBARGO,
) -> int:
    """The CASE_MANAGER's ``Update`` of *embargo_id*, ending it (ADR-0203).

    *cause* is the termination's cause, ``OTHER`` when ``None``.
    """
    return ledger.add(
        "terminate_embargo_on_case",
        "Update",
        CM,
        ended_embargo(embargo_id, cause if cause is not None else _OTHER),
    )


def case_reference(
    reference_id: str,
    *tags: str,
    visibility: str = "private",
    href: str | None = None,
    publisher: str | None = None,
) -> dict[str, Any]:
    """A ``CaseReference`` whose Link carries each CVE tag in *tags* as its
    ``rel`` (ADR-0187), states *visibility* (CM-05-022) and, when given,
    the actor that published it in ``attributedTo`` (CM-05-030)."""
    return {
        **({} if publisher is None else {"attributedTo": publisher}),
        "id": reference_id,
        "type": "CaseReference",
        "url": {
            "type": "Link",
            "href": href or f"https://example.org/{reference_id}",
            "rel": [CVE_REFERENCE_TAG_RELS[tag] for tag in tags],
        },
        "visibility": visibility,
        "published": stamp(0),
        "updated": stamp(0),
    }


def add_reference(ledger: Ledger, reference: dict[str, Any]) -> int:
    """The CASE_MANAGER's ``Add(CaseReference, target=<case>)``, admitting
    *reference* (CM-34-005)."""
    return ledger.add(
        "add_case_reference_to_case", "Add", CM, reference, target=CASE
    )


def offer_reference(
    ledger: Ledger, offerer: str, reference: dict[str, Any]
) -> dict[str, Any]:
    """*offerer*'s ``Offer(Add(CaseReference))`` entry (CM-34-003); returns
    the offer, which the CASE_MANAGER's answer carries."""
    offer: dict[str, Any] = {
        "id": f"urn:uuid:offer-{reference['id']}",
        "type": "Offer",
        "actor": offerer,
        "object": {
            "id": f"urn:uuid:add-{reference['id']}",
            "type": "Add",
            "actor": offerer,
            "object": reference,
            "target": CASE,
        },
    }
    ledger.add(
        "offer_case_reference_to_case",
        "Offer",
        offerer,
        offer["object"],
    )
    return offer


def answer_reference_offer(
    ledger: Ledger, offer: dict[str, Any], *, admit: bool
) -> int:
    """The CASE_MANAGER's ``Accept`` or ``Reject`` of a reference offer
    (CM-34-004), carrying the offer."""
    verb = "accept" if admit else "reject"
    return ledger.add(
        f"{verb}_case_reference_offer",
        verb.capitalize(),
        CM,
        offer,
        inReplyTo=offer["id"],
    )


#: The RSVP deadline of :func:`invited_proposal_ledger`'s invitations.
INVITE_DEADLINE = "2026-02-01T00:00:00Z"


def invited_proposal_ledger() -> Ledger:
    """No embargo in force; a vendor aware of the vul, an embargo proposed
    by the reporter, and the Case Owner and the vendor invited to answer it
    (#6677)."""
    ledger = Ledger()
    ledger.genesis(
        [
            participant(
                OWNER,
                [status("owner-r", OWNER, "RECEIVED")],
                roles=("CASE_OWNER",),
            ),
            participant(
                REPORTER,
                [status("reporter-a", REPORTER, "ACCEPTED")],
                roles=("REPORTER",),
            ),
        ],
        with_embargo=False,
    )
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add(
        "invite_to_embargo_on_case", "Invite", REPORTER, embargo(EMBARGO_2)
    )
    ledger.invite(OWNER, EMBARGO_2, INVITE_DEADLINE)
    ledger.invite(VENDOR, EMBARGO_2, INVITE_DEADLINE)
    return ledger
