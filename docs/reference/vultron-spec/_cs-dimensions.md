## 8. Case State (CS) Dimensions [N]

Case State records what is known about the vulnerability.
It answers two different questions, and it is a compound of two machines because those questions have different owners.

The first is what each vendor has done about the vulnerability: is it aware, does it have a fix, has the fix been deployed?
That is participant-specific — each participant answers for itself.
The second is what the world knows: is the vulnerability public, is there a public exploit, are attacks happening?
That is a fact about the world, shared by the whole case.

The two are tracked separately, as VFD and PXA.
Confusing them is the most consequential error in this part of the model: it leads an implementation to record one participant's action as a change to the state of the world, or to treat a world event as though some participant caused it.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CM-03-004", "CM-03-005", "CM-04-006", "CM-04-010"))
```

### 8.1 VFD — Vendor Aware, Fix Ready, Fix Deployed

VFD records what a **specific participant** has done, so each participant has its own value.
It moves in one direction only, and through its states in a fixed order: a vendor is aware before a fix can be ready, and a fix is ready before it can be deployed.
That ordering leaves four reachable states rather than eight.

{% include-markdown "./includes/_vfd-states-table.md" %}

Because the axes are ordered, the state is written as a single three-letter token in which case indicates progress: `Vfd` means the vendor is aware, the fix is not ready, and nothing is deployed.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CSB-17-006", "CSB-17-007"))
```

Which participant can cause which VFD transition depends on the roles it holds, and is specified at [§13.4.1 Participant-Specific CS Transitions (VFD)](conformance.md#1341-participant-specific-cs-transitions-vfd).

!!! info "See also"
    - [CS Process Model](../../topics/process_models/cs/index.md)
    - [CS States](../../topics/process_models/cs/cs_model.md)

### 8.2 PXA — Public Aware, Exploit Public, Attacks Observed

PXA records the state of the world, not the state of any participant.
There is one PXA value for the case, it is shared case state, and only the CASE_MANAGER writes it ([§10.1 Single-Writer Authority](interactions.md#101-single-writer-authority)).

Unlike VFD, the three axes are independent: any combination can occur, in any order.

{% include-markdown "./includes/_pxa-states-table.md" %}

Independence gives PXA **eight** states — every combination of the three, written by setting each letter to upper or lower case: `pxa`, `Pxa`, `pXa`, `pxA`, `PXa`, `PxA`, `pXA`, `PXA`.

{% include-markdown "../../topics/process_models/cs/pxa_diagram.md" %}

A PXA observation is not tied to any participant's role, because a PXA fact is not any participant's to own — anyone can notice that an exploit has appeared.
Reporting is not the same as the case adopting the observation ([§13.4.2 Participant-Agnostic CS Transitions (PXA)](conformance.md#1342-participant-agnostic-cs-transitions-pxa), [§11.3 Status Adoption: One Authorization Gate](interactions.md#113-status-adoption-one-authorization-gate)).

!!! note "Two PXA states are passed through, not rested in"
    Publishing an exploit makes the vulnerability public.
    The two states in which an exploit is public while the public is unaware — `pXa` and `pXA` — therefore describe a situation that does not persist: they resolve to `PXa` and `PXA`.
    A participant that records an exploit as public records public awareness in the same step, so a case never rests in either state.

    The reverse does not hold.
    Attacks being observed does **not** by itself make the vulnerability public: an attack can be detected without its mechanism being understood or disclosed.
    `pxA` is a state a case can legitimately rest in.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CSB-13-001", "CSB-13-006", "CSB-17-003", "CSB-17-012", "CSB-17-013"))
```

### 8.3 Case State as a Compound Tuple

Case State is the pair `CS = (VFD, PXA)`, giving 4 × 8 = 32 compound states.

Not every ordering among them is reachable.
Each CS event changes one of the six dimensions, once, from not yet happened to happened.
The VFD order of [§8.1 VFD — Vendor Aware, Fix Ready, Fix Deployed](tracking-models.md#81-vfd-vendor-aware-fix-ready-fix-deployed) holds in every compound state.
Two compound states are ephemeral, and each one has a single forced next event.
`vP`, public awareness while the vendor is unaware, is resolved by Vendor Aware.
`pX`, a public exploit while the public is unaware, is resolved by Public Aware.
When a participant writes its own status and the write would enter an ephemeral state, the write also applies the forced event, so that single write changes more than one dimension.
A write that sets X while P is unset also sets P, and a write that sets P while V is unset also sets V.
This compound write is the one exception to the one-dimension rule.
It loses no ordering, because each ephemeral state has only one possible next event.
A status received from another participant is that participant's claim, and the receiver records it exactly as sent.
When the CASE_MANAGER adopts the claim, the case status it records is in the forced form: a claim of `pXa` makes the case `PXa`.
A reported CS history is checked by replaying its events in order from `vfdpxa`, not by comparing timestamps.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CSB-17-001", "CSB-17-002", "CSB-17-014", "CSB-17-008", "CSB-17-009", "CSB-17-004", "CSB-17-005"))
```

The orderings also constrain the embargo.
Public awareness ends an active embargo, because what the embargo keeps from the public is then public.
A public exploit implies public awareness, so it ends an active embargo too.
Observed attacks do not imply public awareness, because attacks can be seen while the vul is not public, so they should end an active embargo but are not required to.
When the CASE_MANAGER adopts a status that sets public awareness or a public exploit while an embargo is active, it terminates the embargo, and it records the CS change before the termination ([§11.3 Status Adoption: One Authorization Gate](interactions.md#113-status-adoption-one-authorization-gate)).
The embargo therefore ends after the CS change that ends it is recorded, not before.
A participant's reported status is recorded on receipt, but it is not the case's state until the CASE_MANAGER adopts it, so a reported public awareness can stand beside an active embargo until then.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CSB-18-002", "CSB-18-003", "VP-09-003", "CSB-04-007", "CSB-05-008", "CSB-12-004", "CSB-13-004", "CSB-14-005", "CSB-05-010", "CSB-06-010"))
```

### 8.4 Receiving CS Messages: Own State vs. Model of Others

A participant holds its own case state and a model of what it believes the other participants' states to be.
Different events update each one.

- **Receiving a VFD message** (`CV`, `CF`, `CD`) updates the receiver's model of the **sender's** VFD state.
  The receiver's own VFD state does not change.
  No acknowledgment is sent: a participant confirms it has the case history by the fact that its ledger replica is unbroken, not by acknowledging each entry ([§4.11 Faults and Acknowledgments](layers.md#411-faults-and-acknowledgments)).
- **Driving one's own VFD transition** happens locally, subject to the role requirements of [§13.4.1 Participant-Specific CS Transitions (VFD)](conformance.md#1341-participant-specific-cs-transitions-vfd), and is then announced.
- **PXA is shared case state**, so an adopted PXA observation updates the case's canonical status rather than any per-participant model ([§11.3 Status Adoption: One Authorization Gate](interactions.md#113-status-adoption-one-authorization-gate)).

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CSB-01-001", "CSB-02-001", "CSB-03-001", "CM-04-002", "CM-04-004", "CM-04-005"))
```

!!! info "See also"
    - [CS Global vs. Local State](../../topics/process_models/model_interactions/_cs_global_local.md)

---
