# Vultron

A federated, decentralized protocol for Coordinated Vulnerability Disclosure (CVD). Vultron
models multi-party CVD (MPCVD) as a set of interacting state machines — Report Management
(RM), Embargo Management (EM), and Case State (CS) — executed as Behavior Trees.

## Language

**Vulnerability (vul)**:
A flaw in a product or system that an attacker could exploit. Abbreviated *vul*, not *vuln*.
*Avoid*: vuln, bug (when the security-relevant sense is intended)

**Coordinated Vulnerability Disclosure (CVD)**:
A process in which a vulnerability is reported to the affected vendor(s), a fix is developed,
and public disclosure is timed to minimize harm.
*Avoid*: responsible disclosure, full disclosure (these have distinct meanings)

**Multi-Party CVD (MPCVD)**:
CVD involving more than two parties — typically a finder/reporter, a coordinator, and multiple
affected vendors. Vultron models MPCVD as the general case; two-party CVD (one reporter,
one vendor) is the special case of that model, not a separate one.
*Avoid*: coordinated disclosure (too generic when multiple vendors are involved);
degenerate case (for two-party CVD — say special case)

**Act**:
One unit of work an actor does in response to one cause: a trigger invocation, the
processing of one inbound delivery, or one scheduled sweep. An act decides and records
as a whole.
*Avoid*: request, job (an act is defined by its cause, not by how it was scheduled)

**Act's instant**:
The single time an act decides and records against. Every deadline the act checks
and every time it records is measured from it, even if the act takes a while to run.
*Avoid*: now, current time (inside an act, there is only the act's instant)

**Case**:
The unit of coordination in Vultron. A case captures all state and history for one MPCVD
engagement: participants, embargo status, report management state, and the canonical ledger.
*Avoid*: ticket, report (a report is what a case coordinates, not the case itself)

**Participant-Specific State**:
State that each participant in a case holds for itself: its report management status,
whether it as a vendor knows of the vul and has a fix ready, whether it as a deployer
has deployed the fix, and its consent to each embargo.
*Avoid*: per-vendor state (deployers and other roles hold it too)

**Participant-Agnostic State**:
State that belongs to the case as a whole and is the same for every participant: whether
the vul is public, whether an exploit is public, whether attacks have been observed, and
the case's embargo status.
*Avoid*: global state, shared state (the case, not the system, is the scope)

**Actor**: A participant in the Vultron protocol — a person, organization, or automated
service that sends and receives protocol messages. Actors have persistent identities
(URIs) and maintain their own DataLayer. *Avoid*: user, agent (in the
protocol-participant sense; see Capability Shapes below)

**Case Manager**:
The participant holding the CASE_MANAGER role in a case. It alone writes the case's
canonical ledger, admits or refuses what participants send, and fans the results out to
them. Authority comes from the role, never from the actor's kind or where it is
hosted, so any actor may hold it, and one actor may manage one case while being a plain
participant in another (ADR-0088).
*Avoid*: treating the Case Manager as a kind of actor; conflating it with the Case Owner

**Case Owner**:
The participant holding the CASE_OWNER role: the actor the case is attributed to, which
may offer roles to others and transfer ownership. Like every participant it holds a
replica and sends its changes through the Case Manager. Usually a different actor from
the Case Manager.
*Avoid*: assuming the Case Owner writes the canonical ledger

**Case Actor**:
The service actor a deployment runs to take the Case Manager role for the cases proposed
to it. Not a human. It has no authority beyond the roles it holds in each case.
*Avoid*: coordinator (an organizational role); using "Case Actor" to mean the Case
Manager role

**Active participant / inert participant**:
A participant is *active* — entitled to case content — when it was seated by case
initialization or has accepted its stub Invite, has not been removed, and, only while an
embargo is active, is a signatory to it. Every other participant record is *inert*:
tracked, but sent no case content (ADR-0213).
*Avoid*: treating roster membership as entitlement to case content

**Stub Invite / full-case Invite**:
The stub Invite (`Invite(VulnerabilityCase preview)[target=Actor]`) asks an actor
to join and creates its inert record; the full-case Invite
(`Invite(whole VulnerabilityCase)[target=Actor]`) later asks a joined participant
to judge the case (ADR-0213, ADR-0121, ADR-0205).
*Avoid*: "the case Invite" without saying which

**Embargo**:
A time-limited agreement among case participants to withhold public disclosure of a
vulnerability until a specified date or condition.
*Avoid*: NDA, hold

**Embargo Register**:
The case's append-only list of every embargo ever proposed on it, each with its own
status (proposed, active, rejected, superseded, cancelled, terminated).
*Avoid*: embargo history (it is a record of status, not a log of events)

**Embargo Management (EM) state**:
The case-level embargo position (`NONE`, `PROPOSED`, `ACTIVE`, `REVISE`, `EXITED`). It is
computed from the Embargo Register, never set directly, and every change to it must
still be one of the EM state machine's transitions. Computing EM from the register adds
a layer under the EM state machine; it does not replace the machine.
*Avoid*: "EM has no transition table", "EM is just a view"

---

## Documents

**Protocol Specification**:
The normative definition of the Vultron protocol, published at
`docs/reference/vultron-spec/`. Together with the Protocol Requirements it is the
normative protocol. Every other description of the protocol (message reference,
conformance matrix, quick reference, formal protocol) is a companion that helps a
reader use the normative set and never adds to it.
*Avoid*: bare "spec" (it also means a requirements spec), "the protocol docs"

**Requirements spec**:
A machine-readable requirements file under `specs/`, holding testable statements about
the protocol, this repository and its documentation. The YAML is the source of truth;
where the Protocol Specification's prose diverges from it, that is a bug.
*Avoid*: "the spec" or "specification" alone (that is the Protocol Specification)

**Protocol Requirements**:
The Protocol and Foundation requirement tiers: what every implementation, in any
language, must obey. Part of the normative protocol.
*Avoid*: "Implementation Requirements" for these tiers

**Implementation Requirements**:
The Architecture, Project and Process requirement tiers: requirements for *this*
implementation. They say how CERT/CC builds its own implementation, not how others
must build theirs.
*Avoid*: reading them as advice to other implementers

**Reference implementation**:
CERT/CC's Python implementation of the protocol, in this repository. It shows one way
to conform; it does not define what conforming means.
*Avoid*: treating its APIs (such as the Trigger API) or demos as part of the protocol

---

## Messages

Canonical definitions: `docs/reference/glossary.md` § Messaging and Protocol, which
also defines **Message Type** and **Protocol Shorthand** for the formal message set
(`RS`, `EP`, …).

**Wire activity**:
An ActivityStreams 2.0 (AS2) activity of a given shape, such as
`Offer(VulnerabilityReport)`, written with the `type` values a sender puts on the
wire, AS2 or Vultron extension (such as `EmbargoEvent`). Parentheses hold an
activity's object; brackets after it name other fields that tell occasions apart —
`Accept(Invite(EmbargoEvent)[target=Actor, context=VulnerabilityCase])`.
*Avoid*: message type (that is the formal message set); AS2 shorthand (a protocol
shorthand is the two-letter code)

**Semantic type**:
What a wire activity means, judged from its shape alone — the same label whether the
activity is sent, received, or written to a case ledger. Vultron's vocabulary is the
complete set of semantic types. Not a Message Type: the two are many-to-many.
Recognizing a semantic type does not imply that a handler for it exists.
*Avoid*: meaning (use *occasion* for the sender's situation); event type (the ledger
field `semanticType` holds a semantic type)

**Occasion**:
A situation in a case that a sender conveys with a particular wire activity, sometimes
narrowed by a distinguishing field value. One semantic type has one or more —
`Add(CaseStatus)` has three.
*Avoid*: meaning, use, event (an occasion is the sender's situation, not a received
event)

**Proof**:
A signature carried inside a wire activity, by which its author vouches for exactly the
content it sent. It travels with the content, so it stays checkable after a relay or a
ledger commit; an activity without a valid proof is refused.
*Avoid*: HTTP signature (that signs one delivery, not the content); "signed message"
without saying whose proof

**Seeded key**:
A prototype actor's key pair, computed from a fixed seed. It makes no security claim and
exists so that tests, demos and documentation examples carry real, repeatable proofs.
*Avoid*: test key, insecure key, production key

---

## Capability Shapes

Vultron's Behavior Trees include **call-out points** — locations where the protocol cannot
proceed automatically and must request input from an external party. Capability shapes are
abstract interface contracts that characterise how those call-out points interact with the
protocol.

**Call-out point**:
A location in a Vultron workflow where the protocol cannot determine the correct next action
on its own and must request input — a fact, a decision, or content — from an external party
(a human, a function, or an external system) before it can continue.
*Avoid*: decision point (reserved for SSVC scoring trees), touchpoint, integration point

**Capability shape**: One of the four abstract interface contracts (Evaluator,
Retriever, Composer, Actuator) that characterises the interaction pattern between a
call-out point and the protocol. A capability shape does not prescribe the
implementation — the implementation (function, human workflow, LLM agent) is a
deployment-time decision. *Avoid*: Coordination Agent (retired; see ADR-0024); "the five
shapes"; "Sentinel shape" (Sentinel is a call-in pattern, not a shape — ADR-0097,
BT-18-013)

**Capability**:
A specific named call-out point with its own blackboard contract (e.g., `EvaluateReportCredibility`).
A capability implements one capability shape for a particular domain context.

**Capability implementation**:
The factory backend fulfilling a capability at runtime. May be a Python function, a human
workflow, a rules engine, or an LLM agent — any callable that honours the blackboard contract.

The canonical capability shapes:

**Evaluator**:
A capability shape that is called by the protocol with a described situation and a set of
options, and returns a structured recommendation or decision. The output shapes what the
Behavior Tree does next.
*Avoid*: advisor, scorer (these are valid sub-types but not the canonical shape name)

**Retriever**:
A capability shape that is called with a query and returns structured facts from an external
source — vendor records, CPE entries, EPSS scores, threat intel, asset inventory, or similar.
Boolean/binary results (yes/no queries) are also Retriever capabilities. The Retriever fetches
what already exists; it does not generate new content.
*Avoid*: lookup, fetcher

**Composer**: A capability shape that is called with context (case state, participants,
prior decisions) and generates a new content artifact — a notification draft, an
advisory, a case summary, a participant invitation. The Composer produces something that
did not exist before. *Avoid*: drafter, writer

**Actuator**: A capability shape that receives a trigger and context, invokes an
external system to cause a side effect (notification dispatch, state write, queue
mutation, API call), and returns SUCCESS when the side effect is confirmed. Does not
produce a content artifact on the blackboard. *Avoid*: executor, dispatcher (these are
valid sub-types but not the canonical shape name)

Not a capability shape:

**Sentinel**:
A **call-in integration pattern**, not a capability shape (ADR-0097, BT-18-013). A process
that monitors a condition and, when it is met, acts on its own initiative — calling a Vultron
trigger endpoint, or emitting protocol messages if it is itself a case participant. The
protocol never consults it, so it has no call-out point, no blackboard contract, and no
backend factory. The discriminator is *who initiates*, not whether the information is
external. Design work belongs to Agentic Participants (#2450).
*Avoid*: watcher, monitor (as standalone names); "Sentinel capability"; "Sentinel shape"

---

## Outside Systems

**Outside system**:
A tracker outside Vultron that holds cases of its own, such as VINCE, GHSA or Jira. Its
cases reach the core through a `CaseReader`, which translates one into a case reading
(ADR-0191, ADR-0197).
*Avoid*: service domain, external tracker (as a coined name)

**Case shadow tool**:
A standalone, read-only tool that reads one case through a case reader on request and
shows Vultron's analysis of it as a dashboard: where the case stands, which desiderata
it meets or breaks, and which options are open. It knows only case ledgers, never the
source behind them, and can follow a live Vultron case as its ledger grows. It advises:
this version does not act in the case, write to the source, or send to participants.
It holds a case in memory, writes it to no persistent storage, and leaves none of it
on the host after its process exits; a transient working file is allowed only if it is
gone by then (ADR-0190).
*Avoid*: case shadow (without "tool"), VINCE shadow (the case shadow tool is not tied
to one source), shadow mode as a server setting (the case shadow tool hosts no actor),
VINCE observer (Observer is a CVD role), VINCE mirror (the case shadow tool analyses;
a mirror only copies)

**Case reader**:
Anything that answers a request for one case with a case reading: a case ledger, plus
the source facts it could not translate and what it inferred or cannot observe
(ADR-0191, ADR-0197). A Vultron case reader returns a CASE_MANAGER's
ledger as it is, with nothing left untranslated; an outside-system case reader, such as
the VINCE case reader, translates that system's case into one. Each is one kind of
connector.
*Avoid*: shadow adapter, VINCE shadow

**Case reading**:
What a case reader returns for one case: the case ledger, unmarked; a citation per
entry; the inferences, each naming its mapping rule and a caveat; the untranslated
facts, each with a reason; and the facts the source can never observe, which a consumer
reads as unknown, never as false (ADR-0197).
*Avoid*: translated case, seeded case

**Case narrative**:
Who did what in a case, when, and which states it changed: one line per case ledger
entry, in ledger order, read from the ledger and never written by hand. A line names the
time the activity claims (and the commit stamp only where it differs), the actor by
display name, the semantic type's registry phrase, the object, and every state change
the entry caused in each state machine the ledger records. Each line is tied to its
entry's log index, so a reader can point at one point of the case's history.
*Avoid*: case story, case timeline (a demo story is written by hand; a narrative is not),
case log (the case ledger is the log the narrative reads)

**Hindsight mark**:
How good the step a case narrative line's entry took was, judged by the case advice open
just before that entry: best (layer 1 of the first band, harm-free then trade-off, that
holds any option), good (harm-free, not best), sub-optimal (trade-off, not best),
neutral (unhelpful with every shift zero, or an entry that changes no state) or bad
(unhelpful with some vendor's shift negative). Two marks grade nothing: chance, an event
no participant chooses, such as a public exploit; and not graded, a state change this
version of the advice does not grade, such as a consent answer, or one with no advice
open before it, each with its reason. Every narrative line has a mark. The vul becoming
public is chance, since the ledger cannot tell a publication from a leak, except after
an embargo that ended on its own terms, when it is graded as a participant's
publication. Beside the band grade, a step that took an option with a band is also
**not beaten** when no option open before it **beats** it, or **beaten** when one does,
naming that option and where it does better, with what the step gained (met or
improved odds) and lost (broke or raised risk), each with its move; a step that did
both is a **trade**, and its mark says what it traded for what (ADR-0235).
*Avoid*: rating, score, verdict (a mark grades one step, never the case); not a move
(every line is an activity the ledger records)

**Margin**:
The time from the event a desideratum names first to the one it names second, by the
CASE_MANAGER's commit stamps: positive when the desideratum was met, negative when it
was broken, and by how much. It says how long, never whether that was good. A
desideratum with only one of its events seen has a bound instead: at least, or at most
minus, the time from that event to the last entry the reading holds. When a close cut
the other event off, the bound names that close, the participant's report close or the
case close, and is measured to it instead of to the last entry.
*Avoid*: delta-t, lead time, gap

**VINCE gateway**:
A component in front of VINCE that speaks Vultron wire activities, such as
`Offer(VulnerabilityReport)`, on one side and the VINCE API on the other, so VINCE takes
part in cases as a protocol peer. It is two-way, unlike the VINCE case reader.
*Avoid*: VINCE bridge (clashes with the behavior-tree bridge), VINCE integration, VINCE
connector (a connector is any plugin to an outside system, and integration does not say
which direction)

---

## Case Advice

**Case advice**:
What each participant of a case could do next from one point in its history: the
open options, each with its outcome shift in every scope, set in option bands. It
advises and never acts; a hindsight mark grades a step by the case advice open before
it.
*Avoid*: move advice, recommendation

**View** (case advice sense):
Whose options the case advice lists, set by one picker: the whole case, or one
participant, which lists only the options it controls. Every view judges the options
on the whole case's desiderata, and shows a shared desideratum in one row for each
reading among the vendors' copies, naming the vendors that share it.
*Avoid*: perspective, desiderata picker

**Scope** (case advice sense):
One vendor in the case, notified or not, holding the desiderata about that vendor,
each group of equivalent desiderata once.
There is no case-wide scope.
*Avoid*: dimension, axis

**Met** (desideratum):
A desideratum whose first event has happened before its second, so nothing later
can break it, whatever the scope of the futures left. An option that causes that
first event locks the desideratum in.
*Avoid*: secured, banked, kept

**In play** (desideratum):
A desideratum that is not yet met or broken and can still be met in some future of
the case from where it stands.
*Avoid*: open (an open option is a different thing), kept, at stake

**Broken** (desideratum):
A desideratum whose second event came first, so no future of the case can meet it,
whatever the scope of the futures left. One that neither event has settled is
broken too when no future meets it and some future still enters its scope.
*Avoid*: lost, failed, out of reach

**No longer applies** (desideratum):
A desideratum that neither of its events has settled and that the case's path has
left without a case to answer, such as `F_i ≺ ExOwn` once the vul is public, as
no embargo can then end on its own terms: neither met nor broken. A report closed
as not valid breaks its validation and acceptance desiderata (SHD-03-025).
Comparing options, it counts as not in play; it is never a loss.
*Avoid*: moot, irrelevant, out of reach, counts as met

**Likelihood zone**:
Where an in-play desideratum stands after an option, by its chance of ending up met:
likely (more than 2/3), toss-up (1/3 to 2/3, both ends included) or unlikely (less
than 1/3). An ordered label, never averaged or added.
*Avoid*: probability band, risk level

**Move mark**:
How an option moved an in-play desideratum against a random next step from where the
case stands: = for no change, + or − for any other rise or fall, ++ or −− for a jump
from unlikely to likely or from likely to unlikely.
*Avoid*: score, delta, gradient

**Meets** (option move):
What an option does to a desideratum that it makes met where it was not. It is for
good: nothing later can break a met desideratum.
*Avoid*: secures, gains (gains names meets and improves odds together)

**Improves odds** (option move):
What an option does to an in-play desideratum that it moves to a higher likelihood
zone than its chance value's, toward met. A later step can undo it. A rise inside a
zone is no move: it shows only as its + mark.
*Avoid*: raises (a + inside a zone raises the likelihood and improves no odds)

**Raises risk** (option move):
What an option does to an in-play desideratum that it moves to a lower likelihood
zone than its chance value's, toward broken. A later step can undo it. A fall inside
a zone is no move: it shows only as its − mark.
*Avoid*: lowers, drops, harms (harm names breaks and raises risk together)

**Breaks** (option move):
What an option does to a desideratum that it makes broken where it was not. It is for
good: no future can meet a broken desideratum.
*Avoid*: loses, gives up (gives up names breaks and raises risk together)

**Beats** (case advice sense):
Option X beats option Y when X is at least as good as Y on every desideratum in view
and better on one, in the order met, likely, toss-up, unlikely, then broken and no
longer applies. Two options that are each better on some desideratum are a trade-off.
*Avoid*: dominates, outranks

**No-harm option**:
An open option that meets or improves the odds of at least one desideratum in view,
breaks none, and raises the risk to none. A move inside a zone shows only as its + or
− mark and is neither gain nor harm. The advice lists what any other option gives up:
what it breaks, then what it raises the risk to.
*Avoid*: safe option, harm-free option, best option

**Neutral option**:
An open option that no option beats and that moves no desideratum to another state or
zone. It changes nothing the advice judges, though it still changes the case; its
marks inside a zone still show.
*Avoid*: no-change option, idle option

**Good practice**:
An action that changes no state the chance model holds, such as monitoring for
attacks, with the role that takes it, its reason and the positions where it applies.
*Avoid*: action rule (an expectation or a good practice now holds what a rule held)

**Expectation** (case advice sense):
A person's claim, checked as a test, that at the positions a pattern matches an
option meets or improves the odds of the desiderata it names. A failed expectation
marks a wrong claim or a blind spot of the chance model, and a person says which.
*Avoid*: authored rule, assertion

**Chance value**:
The expected desiderata outcome of a scope if the case is left to chance from where
it stands: for each desideratum, the mean over every allowed next step in its
chance model (the one-vendor or two-vendor joint model), including events no
participant chooses, such as the vul becoming public.
*Avoid*: baseline, do-nothing value (chance can still pick any participant's option)

**Outcome shift**:
An option's expected outcome minus the chance value, for each scope, in an end part and
an embargo part. A desideratum whose scope the option takes out of reach adds nothing.
The embargo parts decide a band only when every end part is zero,
and dominance only when the end parts are equal.
*Avoid*: lift, gain, score delta

**Dominates**:
Option X dominates option Y when X's end parts are at least as good as Y's in every scope
and better in one, or, with equal end parts, when its embargo parts are. Two options
that trade off against each other do not dominate each other.
*Avoid*: beats, outranks

**Open option**:
An allowed step that a participant chooses in the case's joint model, so it has an
outcome shift for each scope. A step that keeps every state, a step that changes no
vendor's state, and an event no participant chooses, such as a public exploit, are
allowed steps but not open options.
*Avoid*: candidate option, move, open move

**Option band**:
The band an open option falls in, set only by its own outcome shifts, end parts first:
harm-free, trade-off or unhelpful. Any band can be empty.
*Avoid*: rank, rating, grade

**Harm-free option**:
An open option whose deciding parts (end parts, or embargo parts when every end part is
zero) are positive in at least one scope and negative in none.
*Avoid*: safe option, good option, leading option, harm-free move

**Trade-off option**:
An open option whose deciding parts are positive in at least one scope and negative in
at least one.
*Avoid*: mixed option, compromise, trade-off move

**Unhelpful option**:
An open option whose deciding parts are positive in no scope.
*Avoid*: bad option, harmful option, unhelpful move

**Layer**:
An option's depth in the dominance order: layer 1 holds the options no open option
dominates, layer 2 those only layer-1 options dominate, and so on. Inside a band it
sets the option's shade, layer 1 darkest, never an order.
*Avoid*: rank, tier

**Top option**:
A harm-free or trade-off option in layer 1: no open option dominates it.
*Avoid*: best option, optimal option, recommended option, top move

**Leading among yours**:
A mark on a coordinator's harm-free or trade-off option that none of the coordinator's
other open options dominates, shown inside its band.
*Avoid*: your best option, your strongest option

**Action rule**:
A pattern over one vendor's position (its RM, CS and PEC states and the case's EM
state), the CVD role that takes an action there, the action, and the desiderata the
action serves. It names a possibility, not a duty. An action is a CVD practice, and
it makes no option, one option, or several (such as an EM and a PEC option).
*Avoid*: potential action, policy, heuristic, option rule (an action is not an option)

**Authored action rule**:
An action rule a person writes: the claim that its action serves the desiderata it
names.
*Avoid*: manual rule, hand rule

**Generated action rule**:
An action rule read off case advice: the positions of one vendor in which an option gets
the same band for that vendor, grouped into one or more patterns. It is the evidence,
rebuilt by a command and not edited by hand.
*Avoid*: computed rule, learned rule

**Rule disagreement**:
A position at which an authored action rule claims an action serves the vendor and the
band of an option it makes, for that vendor, is unhelpful: the band its deciding part
(the vendor's end part, or its embargo part when the end part is zero) gives in that
vendor's scope alone. It marks a wrong rule or a chance-model blind spot, and it is
shown, not resolved.
*Avoid*: conflict, rule error

**Misplaced rule**:
A position at which an authored action rule names an action whose option the state
machines do not allow there, or that the rule's role may not take. It marks an authoring
error.
*Avoid*: invalid rule, broken rule

**Unclaimed option**:
An option that is harm-free for a vendor at a position where no authored action rule
names an action that makes it: advice the authored rules miss.
*Avoid*: missing rule, orphan option, unclaimed move

**Unscored rule**:
An authored action rule whose action is allowed but has no band, such as a CVD action
that changes no state, or an action whose options case advice does not score. It is
shown with no number, never as an agreement.
*Avoid*: unrated rule

---

## SSVC

**SSVC (Stakeholder-Specific Vulnerability Categorization)**:
A decision-support framework for vulnerability prioritization. SSVC defines decision points,
enumerated answer sets, and decision tables that reduce multiple inputs to a prioritization
outcome. Vultron reuses SSVC decision-point structures to represent process decisions at
call-out points.
*Avoid*: CVSS (a scoring system, not a decision framework)

**Decision point** (SSVC sense):
Within an SSVC tree, a specific question with an enumerated answer set that contributes
to a prioritization outcome. Do not use this term for Vultron workflow call-out points
more broadly.
*Avoid*: (using this term outside the SSVC context)

---

## Demo

**Scenario tree**:
The single authored tree of demo scenarios, rooted at a Reporter who has found a vul
and must choose whom to tell. The presenter of the demo UI walks it by making
choices; it is a choose-your-own-adventure story, not an open-world simulation.
*Avoid*: scenario graph, phylogeny

**Branch point**:
A decision one role faces, such as the Vendor deciding whether to validate a
report or the Reporter deciding where to report. It is defined once and labels
each node of the scenario tree where that decision is made; a decision can recur
on one path, so a node is identified by its path from the root, not by its
branch point.
*Avoid*: decision node (the demo UI's name for a timeline node), fork

**Choice**:
One of the triggers the role at a branch point may call; an edge of the scenario
tree. Only authored choices are offered, never every action the protocol would
allow.
*Avoid*: option (a case advice term), action

**Ending**:
A leaf of the scenario tree.

**Scenario**:
One path through the scenario tree from its root to an ending, registered as a
`vultron-demo` sub-command.
*Avoid*: demo (the whole demo program), story (the tree as a whole)

**Cast**:
The one set of actor containers every scenario of the tree runs on, with the same
container, port and actor id for each member in every scenario. Its members are
numbered, not named for a CVD role, because one container plays different parts in
different scenarios.
*Avoid*: actor slots, the topology, the compose services

**Character actor**:
A cast member with no fixed role, which takes the CVD role the act that seats it gives
it — the role its Invite offers. The first Reporter, Vendor and Coordinator a scenario
seats are not character actors: they always run in the first three cast members.
*Avoid*: extra actor, neutral actor

**Recording**:
The canonical case ledger a scenario writes when it runs, captured deterministically so
that replaying it shows exactly what Vultron did. Each replica is checked against it,
not kept.
*Avoid*: sample log, fixture
