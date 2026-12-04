"""Use cases for received embargo management activities.

One module per verb family (CS-18-001):

- :mod:`.terminate` — the end of an embargo,
  ``Update(EmbargoEvent{status: TERMINATED})``;
- :mod:`.announce` — the CASE_MANAGER's ``Announce`` of the act that ended
  or shortened an embargo (ADR-0203);
- :mod:`.invite` — ``Invite(EmbargoEvent)`` and the resolution of its
  invitee;
- :mod:`.accept` — ``Accept(Invite(EmbargoEvent))``, answered by the
  named embargo's availability, on time or late (MSM-07-012, EMB-17);
- :mod:`.reject` — ``Reject(Invite(EmbargoEvent))``;
- :mod:`.owner_decision` — the case owner's ``Update`` of the
  ``EmbargoEvent`` itself, setting its status (ADR-0122, ADR-0199);
- :mod:`.withdraw` — ``Leave(EmbargoEvent)``, a signatory's withdrawal from
  the embargo in force (MSM-07-010).

Every public name of the former flat ``embargo`` module is re-exported here
(CS-18-003).
"""

from vultron.core.use_cases.received.embargo.accept import (
    AcceptInviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.core.use_cases.received.embargo.announce import (
    AnnounceEmbargoActivationReceivedUseCase,
    AnnounceEmbargoTerminationReceivedUseCase,
)
from vultron.core.use_cases.received.embargo.invite import (
    InviteToEmbargoOnCaseReceivedUseCase,
    resolve_invitee_id,
)
from vultron.core.use_cases.received.embargo.owner_decision import (
    ActivateEmbargoOnCaseReceivedUseCase,
    RejectEmbargoProposalOnCaseReceivedUseCase,
)
from vultron.core.use_cases.received.embargo.reject import (
    RejectInviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.core.use_cases.received.embargo.terminate import (
    TerminateEmbargoOnCaseReceivedUseCase,
)
from vultron.core.use_cases.received.embargo.withdraw import (
    WithdrawFromEmbargoOnCaseReceivedUseCase,
)

__all__ = [
    "AcceptInviteToEmbargoOnCaseReceivedUseCase",
    "ActivateEmbargoOnCaseReceivedUseCase",
    "AnnounceEmbargoActivationReceivedUseCase",
    "AnnounceEmbargoTerminationReceivedUseCase",
    "InviteToEmbargoOnCaseReceivedUseCase",
    "RejectEmbargoProposalOnCaseReceivedUseCase",
    "RejectInviteToEmbargoOnCaseReceivedUseCase",
    "TerminateEmbargoOnCaseReceivedUseCase",
    "WithdrawFromEmbargoOnCaseReceivedUseCase",
    "resolve_invitee_id",
]
