---
stakeholder_type: [project-contributor]
---

# Case Behavior Trees

Auto-generated reference documentation for case management and case state (CS) behavior trees
in `vultron/core/behaviors/case/` and `vultron/core/behaviors/sync/`.

## Requirements

The behavioral requirements for these trees are specified in the
[Architecture Specifications](../specs/architecture.md):

- **CM** — Case Management: governs case proposal, accept/reject, invite, and participant lifecycle
- **CLP** — Case Ledger Processing: governs commit and announce log entry semantics

!!! note

    These behaviors are not directly governed by the protocol-level RMB, EMB, or CSB spec groups.
    They implement case management and ledger replication semantics defined in the architecture specs.

## Accept Case Proposal Tree

Handles acceptance of an incoming case proposal, acted on only when the sender is the actor the proposal was addressed to.
Constructed from
`vultron.core.behaviors.case.accept_case_proposal_received_tree.create_accept_case_proposal_received_tree`.

```python exec="true" idprefix=""
import sys
from pathlib import Path
_repo = Path.cwd()
if str(_repo) not in sys.path:
    sys.path.insert(0, str(_repo))

import py_trees
from vultron.core.behaviors.case.accept_case_proposal_received_tree import (
    create_accept_case_proposal_received_tree,
)
from vultron.core.use_cases.received.case_proposal import (
    AcceptCaseProposalReceivedUseCase,
)

tree = create_accept_case_proposal_received_tree(
    report_id="urn:uuid:report-1",
    case_actor_id="urn:uuid:actor-1",
    sender_rule=AcceptCaseProposalReceivedUseCase.sender_entitlement,
)
print("```")
print(py_trees.display.unicode_tree(tree))
print("```")
```

## Reject Case Proposal Tree

Handles rejection of an incoming case proposal, acted on only when the sender is the actor the proposal was addressed to.
Constructed from
`vultron.core.behaviors.case.reject_case_proposal_received_tree.create_reject_case_proposal_received_tree`.

```python exec="true" idprefix=""
import sys
from pathlib import Path
_repo = Path.cwd()
if str(_repo) not in sys.path:
    sys.path.insert(0, str(_repo))

import py_trees
from vultron.core.behaviors.case.reject_case_proposal_received_tree import (
    create_reject_case_proposal_received_tree,
)
from vultron.core.use_cases.received.case_proposal import (
    RejectCaseProposalReceivedUseCase,
)

tree = create_reject_case_proposal_received_tree(
    report_id="urn:uuid:report-1",
    sender_actor_id="urn:uuid:actor-1",
    sender_rule=RejectCaseProposalReceivedUseCase.sender_entitlement,
)
print("```")
print(py_trees.display.unicode_tree(tree))
print("```")
```

## Accept Invite Tree

Handles acceptance of a case invitation. Constructed from
`vultron.core.behaviors.case.accept_invite_tree.create_accept_invite_actor_to_case_tree`.

```python exec="true" idprefix=""
import sys
from pathlib import Path
_repo = Path.cwd()
if str(_repo) not in sys.path:
    sys.path.insert(0, str(_repo))

import py_trees
from vultron.core.behaviors.case.accept_invite_tree import (
    create_accept_invite_actor_to_case_tree,
)
from vultron.core.use_cases.received.actor.invite import (
    AcceptInviteActorToCaseReceivedUseCase,
)

tree = create_accept_invite_actor_to_case_tree(
    case_id="urn:uuid:case-1",
    invitee_id="urn:uuid:actor-1",
    invite_id="urn:uuid:invite-1",
    sender_rule=AcceptInviteActorToCaseReceivedUseCase.sender_entitlement,
)
print("```")
print(py_trees.display.unicode_tree(tree))
print("```")
```

## Commit Log Entry Tree

Commits a new entry to the case ledger and fans it out to participants. Constructed from
`vultron.core.behaviors.sync.commit_tree.create_commit_log_entry_tree`.
The tree is built with no entry: it records the one the node ahead of it writes to the blackboard, so every committing node holds the same subtree as its child.

```python exec="true" idprefix=""
import sys
from pathlib import Path
_repo = Path.cwd()
if str(_repo) not in sys.path:
    sys.path.insert(0, str(_repo))

import py_trees
from vultron.core.behaviors.sync.commit_tree import create_commit_log_entry_tree

tree = create_commit_log_entry_tree()
print("```")
print(py_trees.display.unicode_tree(tree))
print("```")
```

## Add Log Entry Tree

Processes an incoming ledger entry the CASE_MANAGER added to the case's ledger. Constructed from
`vultron.core.behaviors.sync.add_log_entry_tree.create_add_log_entry_tree`.

```python exec="true" idprefix=""
import sys
from pathlib import Path
_repo = Path.cwd()
if str(_repo) not in sys.path:
    sys.path.insert(0, str(_repo))

import py_trees
from vultron.core.behaviors.sync.add_log_entry_tree import create_add_log_entry_tree
from vultron.core.use_cases.received.sync import AddLedgerEntryReceivedUseCase

tree = create_add_log_entry_tree(
    sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement,
)
print("```")
print(py_trees.display.unicode_tree(tree))
print("```")
```
