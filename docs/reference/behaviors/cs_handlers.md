---
stakeholder_type: [project-contributor]
---

# Case State Behavior Trees

Auto-generated reference documentation for the Case State (CS) receive-side behavior trees
in `vultron/core/behaviors/status/`.

## Requirements

The behavioral requirements for these trees are specified in the
[Requirements Catalog](../vultron-spec/requirements/index.md):

- [RSH-01](../vultron-spec/requirements/message-processing.md#protocol-rsh-01) — StatusAdoptionGate (participant status adoption)
- [RSH-03](../vultron-spec/requirements/message-processing.md#protocol-rsh-03) — ThreatTerminationBranchNode (embargo teardown)
- [RSH-04](../vultron-spec/requirements/message-processing.md#protocol-rsh-04) — CaseStatus emission authority and outbound emit invariant
- [RSH-09](../vultron-spec/requirements/message-processing.md#protocol-rsh-09) — Whole accept or reject of a received status
- [CSB-17](../vultron-spec/requirements/state-behavior.md#protocol-csb-17) — CS compound state and history validity
- [CSB-18](../vultron-spec/requirements/state-behavior.md#protocol-csb-18) — Cross-machine state entailments

## Add Case Status Tree

Handles receipt of an `Add(CaseStatus, target=<case>/statuses)` activity, which a participant replica admits from the case's CASE_MANAGER alone (RSH-04-005).
It runs the idempotency check, ephemeral-state guard, history-prefix guard and a whole accept-or-reject check of EM and P/X/A, and writes nothing: the replica takes the status from the ledger.
Constructed from
`vultron.core.behaviors.status.add_case_status_tree.add_case_status_tree`.

```python exec="true" idprefix=""
import sys
from pathlib import Path
_repo = Path.cwd()
if str(_repo) not in sys.path:
    sys.path.insert(0, str(_repo))

import py_trees
from vultron.core.models.events.status import AddCaseStatusToCaseReceivedEvent
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.behaviors.status.add_case_status_tree import add_case_status_tree
from vultron.core.use_cases.received.status import AddCaseStatusToCaseReceivedUseCase

tree = add_case_status_tree(
    AddCaseStatusToCaseReceivedEvent(
        activity_id="a1",
        actor_id="actor1",
        ledger_position=LedgerPosition(log_index=-1, entry_hash="0" * 64),
    ),
    sender_rule=AddCaseStatusToCaseReceivedUseCase.sender_entitlement,
)
print("```")
print(py_trees.display.unicode_tree(tree))
print("```")
```

## Add Participant Status Tree

Handles receipt of an `Add(ParticipantStatus, target=<participant>/statuses)` activity at the CASE_MANAGER, the only receiver it is sent to.
A participant replica refuses it at the path stage, because a replica takes participant status from the case ledger (PCR-03-001, RSH-08-003).
The tree is built on the case the status's own `context` names.
A door refuses a target participant the receiver holds no record of (HP-08-014), or one recorded in another case than the status names (HP-08-013), before the sender guard runs.
An `Add` whose activity `context` names a different case than its status never reaches the tree: the parser refuses it, as it refuses any activity whose parts name different cases (HP-08-015).
Implements the StatusAdoptionGate workflow (ADR-0210, RSH-01): verifies the sender is a participant, appends the raw peer status, then gates adoption: a non-owner's newly raised P, X or A with no supporting evidence, or with evidence not verified to support it, is recorded but not adopted (RSH-07-009, RSH-07-010), and any other status goes to the adoption call-out; the verification is the `VerifyPublicStateEvidence` call-out, whose default answers verified; an adopted P, X or A ends an active embargo in the same act, because the adoption also authorizes the teardown (ADR-0166).
An adopted P, X or A reaches the case status here, and nowhere else on the received side (RSH-01-003).
Whether or not the status is adopted, each evidence reference its public-state bases link that the case lacks is added as its own `Add(CaseReference)` entry, with the visibility its sender stated (CM-34-013, CM-05-022).
Constructed from
`vultron.core.behaviors.status.add_participant_status_tree.add_participant_status_tree`.

```python exec="true" idprefix=""
import sys
from pathlib import Path
_repo = Path.cwd()
if str(_repo) not in sys.path:
    sys.path.insert(0, str(_repo))

import py_trees
from vultron.core.models.events.status import AddParticipantStatusToParticipantReceivedEvent
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.behaviors.status.add_participant_status_tree import (
    add_participant_status_tree,
)
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)

tree = add_participant_status_tree(
    AddParticipantStatusToParticipantReceivedEvent(
        activity_id="a1",
        actor_id="actor1",
        ledger_position=LedgerPosition(log_index=-1, entry_hash="0" * 64),
    ),
    case_id="https://example.org/cases/case1",
    sender_rule=AddParticipantStatusToParticipantReceivedUseCase.sender_entitlement,
)
print("```")
print(py_trees.display.unicode_tree(tree))
print("```")
```
