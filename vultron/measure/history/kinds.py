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
"""The kinds of event a case event history names (CEH-03-002).

:class:`EventKind` names every CVD event that is not a case-state event,
which :class:`~vultron.core.states.cs_invariants.CSEvent` names, and
:data:`CaseEventKind` is their union.  The sets here group the kinds by the
fields their events carry and by whom they belong to (CEH-03-003).
"""

from __future__ import annotations

from enum import StrEnum

from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM


class EventKind(StrEnum):
    """Every CVD event a case records that is not a case-state event.

    Together with :class:`CSEvent` this is the closed enumeration of event
    kinds (CEH-03-002); :data:`CaseEventKind` is the union.
    """

    #: A participant's report management enters ``RM.RECEIVED``.
    REPORT_RECEIVED = "report_received"
    #: ... enters ``RM.INVALID``.
    REPORT_INVALID = "report_invalid"
    #: ... enters ``RM.VALID``.
    REPORT_VALID = "report_valid"
    #: ... enters ``RM.DEFERRED``.
    REPORT_DEFERRED = "report_deferred"
    #: ... enters ``RM.ACCEPTED``.
    REPORT_ACCEPTED = "report_accepted"
    #: ... enters ``RM.CLOSED``.
    REPORT_CLOSED = "report_closed"
    #: A participant accepted its invitation to the case (CEH-04-010).
    JOINED = "joined"
    #: A participant was sent an embargo Invite to one embargo register
    #: entry: its consent row became ``INVITED`` with an RSVP deadline
    #: (CEH-04-017).  The first stub Invite's row records no deadline and
    #: is none; a re-issued stub's row records one (CM-11-016).
    CONSENT_INVITED = "consent_invited"
    #: A participant agreed to one embargo register entry (CEH-04-008).
    CONSENT_AGREED = "consent_agreed"
    #: A participant declined one embargo register entry.
    CONSENT_DECLINED = "consent_declined"
    #: A participant's invitation to one embargo register entry timed out.
    CONSENT_TIMED_OUT = "consent_timed_out"
    #: An embargo register entry was proposed: the entry recording its
    #: proposal opened it (CEH-04-024).  A relayed copy of the proposal and
    #: a re-invitation after a late ``Accept`` open no entry, so are none
    #: (EMB-17-003).
    EMBARGO_PROPOSED = "embargo_proposed"
    #: An embargo register entry left ``PROPOSED`` because the Case Owner
    #: rejected it (CEH-04-025).
    EMBARGO_REJECTED = "embargo_rejected"
    #: An embargo register entry left ``PROPOSED`` because it was cancelled:
    #: abandoned at a threat signal (EMB-16-001), or closed by the
    #: termination of the embargo it revised (EP-08-004, CEH-04-025).
    EMBARGO_CANCELLED = "embargo_cancelled"
    #: An embargo register entry went into force on the case (CEH-04-005).
    EMBARGO_START = "embargo_start"
    #: The embargo in force ended (CEH-04-005, CEH-04-006).
    EMBARGO_EXIT = "embargo_exit"
    #: The Case Owner closed the case with its ``Leave(VulnerabilityCase)``
    #: (CEH-04-018, CM-23-002).
    CASE_CLOSED = "case_closed"
    #: The case first holds a mitigation: the first admitted case reference
    #: tagged ``mitigation`` (CEH-04-029, ADR-0228).
    MITIGATION_AVAILABLE = "mitigation_available"
    #: A mitigation is first public: the first admitted public case
    #: reference tagged ``mitigation``, disclosing the vul or not
    #: (CEH-04-030).
    MITIGATION_PUBLISHED = "mitigation_published"
    #: The case first holds a detection: the first admitted case reference
    #: tagged ``signature`` (CEH-04-029).
    DETECTION_AVAILABLE = "detection_available"
    #: A detection is first public: the first admitted public case
    #: reference tagged ``signature`` (CEH-04-030).
    DETECTION_PUBLISHED = "detection_published"
    #: The vul and its fix are both public: the later of the first admitted
    #: public case reference tagged ``patch`` and public awareness
    #: (CEH-04-031).
    FIX_PUBLISHED = "fix_published"


#: The closed enumeration of event kinds (CEH-03-002).
CaseEventKind = EventKind | CSEvent

#: The report-management event each RM state entered yields (CEH-04-002).
#: ``RM.START`` is the state before any report, so entering it is no event.
RM_EVENT_KINDS: dict[RM, EventKind] = {
    RM.RECEIVED: EventKind.REPORT_RECEIVED,
    RM.INVALID: EventKind.REPORT_INVALID,
    RM.VALID: EventKind.REPORT_VALID,
    RM.DEFERRED: EventKind.REPORT_DEFERRED,
    RM.ACCEPTED: EventKind.REPORT_ACCEPTED,
    RM.CLOSED: EventKind.REPORT_CLOSED,
}

#: The consent answer each answered row state records (CEH-04-008).
CONSENT_EVENT_KINDS: dict[EmbargoConsentState, EventKind] = {
    EmbargoConsentState.INVITED: EventKind.CONSENT_INVITED,
    EmbargoConsentState.AGREED: EventKind.CONSENT_AGREED,
    EmbargoConsentState.DECLINED: EventKind.CONSENT_DECLINED,
    EmbargoConsentState.TIMED_OUT: EventKind.CONSENT_TIMED_OUT,
}

CONSENT_KINDS: frozenset[EventKind] = frozenset(
    {
        EventKind.CONSENT_INVITED,
        EventKind.CONSENT_AGREED,
        EventKind.CONSENT_DECLINED,
        EventKind.CONSENT_TIMED_OUT,
    }
)
#: The case's events about one embargo register entry.
EMBARGO_KINDS: frozenset[EventKind] = frozenset(
    {
        EventKind.EMBARGO_PROPOSED,
        EventKind.EMBARGO_REJECTED,
        EventKind.EMBARGO_CANCELLED,
        EventKind.EMBARGO_START,
        EventKind.EMBARGO_EXIT,
    }
)
#: The events of an embargo register entry leaving ``PROPOSED`` with no
#: embargo put in force (CEH-04-025).
PROPOSAL_CLOSED_KINDS: frozenset[EventKind] = frozenset(
    {EventKind.EMBARGO_REJECTED, EventKind.EMBARGO_CANCELLED}
)
#: The event of a proposal each closing register status records
#: (CEH-04-025).
CLOSED_PROPOSAL_KINDS: dict[EmbargoRegisterStatus, EventKind] = {
    EmbargoRegisterStatus.REJECTED: EventKind.EMBARGO_REJECTED,
    EmbargoRegisterStatus.CANCELLED: EventKind.EMBARGO_CANCELLED,
}
#: The embargo events that carry the embargo's end time (CEH-04-026,
#: CEH-04-027).
END_TIME_KINDS: frozenset[EventKind] = frozenset(
    {EventKind.EMBARGO_PROPOSED, EventKind.EMBARGO_START}
)

#: The defensive facts read from admitted tagged case references
#: (CEH-04-029 to CEH-04-032, ADR-0228).  Each names the reference it was
#: read from.
DEFENSIVE_KINDS: frozenset[EventKind] = frozenset(
    {
        EventKind.MITIGATION_AVAILABLE,
        EventKind.MITIGATION_PUBLISHED,
        EventKind.DETECTION_AVAILABLE,
        EventKind.DETECTION_PUBLISHED,
        EventKind.FIX_PUBLISHED,
    }
)

#: The kinds that belong to the case rather than to one participant: the
#: public state, the embargo, the defensive facts and the case's close
#: (SDO-03-001, ADR-0122, ADR-0228).
CASE_KINDS: frozenset[CaseEventKind] = frozenset(
    {
        CSEvent.P,
        CSEvent.X,
        CSEvent.A,
        *EMBARGO_KINDS,
        *DEFENSIVE_KINDS,
        EventKind.CASE_CLOSED,
    }
)


class EventScope(StrEnum):
    """Whom an event belongs to (CEH-03-003, CEH-03-004)."""

    PARTICIPANT = "participant"
    CASE = "case"


def scope_of(kind: CaseEventKind) -> EventScope:
    """Return whether events of *kind* belong to the case or a participant."""
    return EventScope.CASE if kind in CASE_KINDS else EventScope.PARTICIPANT
