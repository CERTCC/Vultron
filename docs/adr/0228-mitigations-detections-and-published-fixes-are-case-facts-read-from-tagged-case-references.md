---
status: accepted-provisional
status_override: >-
  Revision 2 edited in place in epoch 2 by the maintainer's choice, rather than superseded:
  asked whether a yes "also approves editing it in place to describe one three-valued field
  instead of 'two fields', with its revision number bumped", the maintainer answered "yes,
  but the middle value needs to be public_not_disclosing or something similar to make it
  clear which is which" (2026-12-09, PR #7172). Revision 3 edited in place for #7125,
  whose approach asks to "amend ADR-0226, ADR-0228 and ADR-0230 where a rule depends on
  authored rules compared with bands": case advice judges goal by goal (ADR-0235).
  Revision 4 edited in place in epoch 2 to settle two lines that disagreed on a
  `public_not_disclosing` reference tagged `exploit`. The maintainer answered: "it's not
  clear why you'd want this kind of reference in the case. why is the exploit tool
  relevant if it's not about this vul? I'm going to go with this guidance which I think
  is more general: when something could be ambiguous, being explicit about it is better
  than letting ambiguity resolve by interpretation that could vary from one actor to
  another. So I'd just say that the references have to be declarative, which might mean
  that we require the clarity to be present, not merely that it's "if absent, assume
  X"." (2026-12-10, PR #7275). Asked whether that combination is refused, the maintainer
  then answered: "i think the exploit + public and disclosing rule makes sense. but i'd
  also prefer that to be in the validation at the sender side too, so it's an error at
  object creation not just on receipt." (2026-12-10, PR #7275). Revision 5 edited in
  place in epoch 2 for #7331, applying the maintainer's standing answer "update ADRs in
  place where appropriate is approved" (Epic #6832): asked who a published mitigation
  credits, the maintainer chose option (b), "the reference states its publisher": "I
  think b holds for exactly the "be declarative" reason" (2026-12-11, Issue #7331).
date: 2026-12-03
created: 2026-12-03
updated: 2026-12-11
revision: 5
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interview of Issue #6714; ADR-0174; ADR-0182;
  ADR-0200; ADR-0216; ADR-0235; specs/case-management.yaml CM-34;
  specs/behavior-tree-integration.yaml BT-20
informed: []
stakeholder_type: [project-contributor]
---

# Mitigations, Detections and Published Fixes Are Case Facts Read From Tagged Case References

## Context and Problem Statement

Some authored action rules serve defense: publish a mitigation, publicize it, publish a detection for exploits or attacks ([ADR-0216](archived/0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md)).
The case-state model has no mitigation or detection event, so no desideratum can name one and the case shadow tool cannot measure these rules.
Case advice reads a published mitigation only as a publication: the first one causes public awareness (P), and a later one changes nothing.

Information being public is not the same as a participant deliberately publishing useful information.
A mitigation also matters before it is public: a workaround that the participants hold during an embargo protects the participants who deploy it.
And a public fix is a narrower fact than public awareness: a public fix implies that the vul is public, but a public vul does not imply a public fix.

A publication can also be useful without disclosing the vul.
A hardening advisory that does not say why, a silent patch, or a detection signature for the attack behavior can be public while no adversary could reproduce the vul from it.
Ending an embargo on such a publication, or on a rumor, is a cost of its own.

A case can already hold a case reference whose link carries the CVE reference tags, among them `mitigation`, `signature` and `patch`.
The CASE_MANAGER admits a reference offer as its own ledger entry (CM-34-005).
But a reference does not say whether the resource it points at is public, nor whether it discloses the vul.

How does a case record that a mitigation, a detection or a fix is available to the participants, or published, so that the desiderata can order those facts?

## Decision Drivers

- A measure reads only what the ledger records, as a value from a fixed set.
- The case-state machines track a vendor's fix path and the public state; mitigation deployment is tracked outside the protocol (BT-20-006).
- A mitigation often exists first as text in a case Note, with no external link.
- The desiderata prefer a fix to a mitigation, and any defense before public awareness, a public exploit or observed attacks to none.
- The case's state does not contradict its own records.
- A publication ends an embargo only when it discloses the vul, and a teardown on a rumor is to be avoided.
- Adopting a reported public state waits for the Case Owner's authorization by default (RSH-07-001), and a participant's claims about the case do not contradict each other.

## Considered Options

- Case facts read from tagged case references that state whether their resource is private, public, or public and disclosing the vul
- Every public defense reference discloses the vul
- New positions in the case-state model
- A publication activity of its own
- Facts inferred from when a reference is admitted

## Decision Outcome

Chosen option: "Case facts read from tagged case references that state whether their resource is private, public, or public and disclosing the vul", because it reuses a record the case already ledgers, keeps the case-state machines as they are, separates "available to the participants" from "published", and ends an embargo only on an explicit disclosure that the Case Owner has authorized.

The decision has five parts.

1. **A case reference states its resource's visibility in one three-valued field.**
   The value is `private`, `public_not_disclosing` or `public_disclosing`, so a reference cannot claim that a private resource discloses the vul.
   The participant that offers a reference states it, and the CASE_MANAGER records it as offered.
   A resource is `public_disclosing` when it is public and would let an adversary reproduce the vul in short order; knowing only that a product has a problem does not, by itself, disclose it.
   A private copy that is later published is a second reference to the public copy.
   A reference also states, in `attributedTo`, the actor that published its resource, which need not be the participant that offers the reference.
   A public reference tagged `mitigation` or `signature` must state it: creating one without it fails, at its sender and wherever it is parsed, so no receiver infers a publisher.
   A `private` reference publishes nothing and needs none, and a `patch` reference needs none, since a published fix counts for every vendor.
2. **A reference may point at a case Note.**
   A mitigation or detection written as text in a case Note is made a fact by a reference tagged `mitigation` or `signature`, `private`, whose link is the Note's id.
   The reference is the one structured claim; the Note holds the content.
3. **The event history derives five case-level facts.**
   Mitigation available and detection available come from the first admitted reference tagged `mitigation` or `signature`.
   Mitigation published and detection published come from the first admitted public reference tagged `mitigation` or `signature`, whether it discloses the vul or not, so either can come before public awareness.
   Fix published is a part of public awareness, the vul and its fix both public: it occurs at the later of the first admitted public reference tagged `patch` and public awareness, so a silent patch becomes fix published when the vul becomes public.
   A published fact also makes its available fact true, at the same entry when none came before.
   Each fact names the publisher its reference states, and the measures credit and hold back that publisher, not the participant that offered the reference.
   Public awareness itself comes only from the case status the CASE_MANAGER adopts, never from a reference.
4. **A reference states its claim explicitly, and one that implies a public state agrees with its sender's own status.**
   A `public_disclosing` reference implies public awareness, and a `public_disclosing` reference tagged `exploit` implies a public exploit too.
   A `public_not_disclosing` reference tagged `exploit` has no single meaning: a public exploit for this vul would let an adversary reproduce it, and an exploit that is not for this vul has no place in the case.
   A `public_not_disclosing` reference tagged `exploit` is invalid: creating one fails, at its sender and wherever it is parsed, so no receiver interprets it, and the error tells its sender to mark it `public_disclosing` or drop the `exploit` tag.
   A reference that implies a state is valid only when the offerer's own participant status already asserts that state.
   The offerer's trigger refuses to send one that its status does not support.
   The CASE_MANAGER refuses whole an offer whose reference implies a state that the sender's recorded status does not assert: it records nothing and sends the sender a refusal notice that names the missing state.
   A reference never adopts a state for the case.
   The case becomes public, or its exploit public, only through a participant's status claim and the Case Owner's authorization of it (RSH-07-001), with the publication as the evidence of the claim's basis ([ADR-0226](0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md)).
   A `public_not_disclosing` reference implies no state.
   A Case Owner that judges a `public_not_disclosing` reference to disclose the vul may claim public awareness itself.
5. **The desiderata order the new facts beside the original twelve.**
   The original twelve stay as they are.
   New desiderata give a fallback credit to a mitigation where a fix is missing, reward a published detection before attacks, and reward a fix before a mitigation or a detection, by the reading of [ADR-0227](0227-a-desideratum-a-before-b-holds-unless-b-comes-first.md).
   The catalog that lists them is `docs/topics/measuring_cvd/what_makes_a_case_go_well.md`.

### Consequences

- Good, because the defensive action rules can name a desideratum, and case advice judges the acts that cause the new facts.
- Good, because a mitigation held during an embargo counts, while its publication stays a separate fact.
- Good, because fix published becomes a fact apart from public awareness.
- Good, because an embargo ends on a published defense only through a public-state claim the Case Owner authorized, never on a reference alone.
- Good, because a participant cannot offer a disclosing or exploit reference that contradicts its own status, and the sender and the receiver check the same rule.
- Good, because no receiver interprets an ambiguous reference, so two actors cannot read the same reference two ways.
- Good, because a published mitigation or detection credits the participant that published it, not the one that passed its link along.
- Neutral, because a case whose participants offer no tagged references measures the same as today, with no defensive fact.
- Bad, because a case reference gains a required field, which changes the stored model and the wire format.
- Bad, because whether a publication would let an adversary reproduce the vul is a judgment the offerer makes, and two participants can judge the same resource differently.
- Bad, because a participant can tag a reference wrongly, and the protocol cannot check it; the tag is a claim, recorded as its author made it.

## Validation

The requirements that carry each part name their tests.
A demo recording offers a private mitigation during an embargo and a public patch at disclosure, and the event history shows each fact at its entry.

## Pros and Cons of the Options

### Case facts read from tagged case references that state whether their resource is private, public, or public and disclosing the vul

- Good, because the CASE_MANAGER already admits and ledgers references.
- Good, because the CVE reference tags already name the kinds of resource.
- Bad, because the visibility field is new.

### Every public defense reference discloses the vul

A public reference tagged `mitigation`, `signature` or `patch` adopts public awareness.

- Good, because the reference needs only the public marker.
- Bad, because a hardening advisory, a silent patch or a behavior signature would end an embargo without disclosing anything an adversary could use.

### New positions in the case-state model

A mitigation position in the public state, or a mitigation step on the vendor fix path.

- Good, because the facts become states that the transition rules can constrain.
- Bad, because the core states, their invariants, the legacy oracle, the stored state and every chance model change together.
- Bad, because a mitigation is not one vendor's step, and mitigation deployment is tracked outside the protocol.

### A publication activity of its own

A message that publishes a mitigation, an exploit or an advisory, with its content or a pointer.

- Good, because publication becomes an act that a participant takes, with its own semantics.
- Bad, because it needs a new message type, a pattern and a use case before any measure can read it.
- Neutral, because it can come later and produce the same facts; the follow-up Idea #6912 weighs it.

### Facts inferred from when a reference is admitted

A mitigation reference admitted at or after public awareness counts as published.

- Good, because nothing on the wire changes.
- Bad, because a private workaround recorded after public awareness reads as published.

## More Information

The Tasks that carry this decision are children of Epic #6721.
Whether a published vul and a published fix should become separate case states (Issue #6911), and whether a publication is an activity of its own (Issue #6912), are follow-up Ideas.
Mitigation deployed is a per-deployer fact, not a case fact, and is not decided here: Issue #1955 records it as another kind of participant status update, beside fix deployed.
