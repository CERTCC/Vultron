---
status: accepted-provisional
status_override: >-
  Decided by the maintainer in the interview on case advice of 2026-12-08;
  rule 7 amended by the maintainer on 2026-12-09 to one picker for whose
  options (#7155); rules 1 and 7 amended on 2026-12-10 to give each
  embargo Invite a goal of its invitee (#7043).
date: 2026-12-08
created: 2026-12-08
updated: 2026-12-10
revision: 4
amended: "2026-12-10"
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the grill-with-docs interview on case advice of 2026-12-08;
  Epic #7114, Idea #7115, Idea #7116; #6450 (pathology spike); #6492 and draft
  PR #7111 (embargo protection); draft PR #7108 (measuring-CVD spine); ADR-0060;
  ADR-0182; ADR-0190; ADR-0234; docs/topics/measuring_cvd/
informed: Vultron implementers
supersedes:
  - 0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md
  - 0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md
partially_superseded_by: [0240-an-authored-rule-asserts-a-goal-whose-premise-the-chance-model-leaves-out-and-is-not-checked-on-it.md]
stakeholder_type: [project-contributor]
---

# Case Advice Judges Each Option Goal by Goal, by What It Meets, Breaks and Leaves in Play

## Context and Problem Statement

The case shadow shows, for each participant of a case, the options open to them next (ADR-0190).
ADR-0200 put each option in a band (harm-free, trade-off or unhelpful) by its outcome shift: the change in each vendor's expected desiderata outcome, summed over that vendor's desiderata with rarity weights, against a random next step.
ADR-0216 compared action rules that a person writes with action rules generated from those bands.

The goal of CVD is not only to do better than chance.
It is to reach the best outcome that is still possible from where the case stands.
The best outcome is a future in which every desideratum still open ends up met.

A summed expected shift cannot show what an analyst needs to judge that:

- Which desiderata an option meets now, which it breaks, and which it leaves open.
- How much has to go right for an open desideratum to be met, and who controls it.
- Whether an option takes nothing away from anyone.

For example, "publish now while vendor 5 has no fix" can have a high expected shift and still break vendor 5's fix before public.
"Keep the embargo until all five vendors have a fix" keeps every vendor's fix before public open, but only if vendors 3 to 5 deliver and nothing leaks.
A band hides the first trade-off inside a sum and cannot show the second risk at all.

The question: **how does case advice describe and compare the open options, so that an analyst sees what each option gains, loses and puts at risk, desideratum by desideratum?**

## Decision Drivers

- The advice informs the decider and does not decide.
  A real trade-off is shown with what each side gives up, and nothing resolves it in silence.
- The advice prefers an option that keeps good outcomes possible over one that closes them.
- An outcome that is already secured is worth more than one that is only still possible.
- No weights between desiderata and no weights between vendors.
  The rarity weight `1 − f_d` measures how hard a desideratum is to meet by chance, not how much it matters.
- The chance model is provisional, so the advice does not depend on fine differences in its numbers.
- A CVD case is a cooperative game: an option that serves one participant and harms another is a trade-off, not a gain.
- One list of things that a participant could do next, not two.

## Considered Options

- Keep the bands, and show reachable outcomes beside them (Idea #7115 as first filed)
- Judge each option desideratum by desideratum, with a state and a likelihood zone for each, and compare options by those states
- The same, with likelihoods that assume every participant plays its best for the case
- One case score

## Decision Outcome

Chosen option: "Judge each option desideratum by desideratum, with a state and a likelihood zone for each, and compare options by those states", because it is the only option that shows what each option secures, breaks and leaves at risk without adding desiderata or vendors into one number.

1. **A desideratum has one state after each option.**
   - **Met**: its first event has happened before its second, so nothing later can break it.
     An option that causes the first event locks the desideratum in.
   - **Broken**: its second event came first, so no future can meet it, whatever the scope of the futures left.
     A desideratum that neither event has settled is broken too when some future still enters its scope and no future meets it.
   - **No longer applies**: neither event has settled it, and the case's path has left it without a case to answer, such as `F_i ≺ ExOwn` once the vul is public, as no embargo can then end on its own terms.
     It is neither met nor broken, and the advice does not call it a loss.
   - **In play**: not met, not broken, and still possible in some future of the case.
   - **Unknown**: it orders an event that the case's source cannot observe, so nothing can say whether that event happened.
   - **Not scored**: the vendor's case stands in no state of the desideratum's chance model.

   These are the states of the desideratum status that the measures give for a case at any point, so a case's standing and case advice use one list.
   The status of a case's history and the state after an option differ only in where the case stands.
   How a case score counts a desideratum that no longer applies is a scoring rule of ADR-0182, not a state.

   The desiderata are the whole catalog that case advice uses, not only the original twelve: each vendor's desiderata of every theme, each group of equivalent desiderata once.
   `V_i ≺ F_j` stays out (#6502).

   The catalog also holds one order goal for each embargo Invite of the case, for its invitee, a reporter and a coordinator included: the answer comes before the Invite's timeout (#7043).
   An answer, agree or decline, makes it met, and a timeout at the RSVP deadline makes it broken.
   It no longer applies when the Invite ends uncounted: its embargo is rejected, cancelled, replaced or ended before an answer, or the case's close times it out before its deadline (CM-23-014).
   While the Invite is open it is in play, with the likelihood 2/3 from every point, so its mark is = unless an option answers it or ends it (`path_preference_chance.md` § "Answered Invites: 2/3").
   Each Invite ends once, by its first answer or timeout, so a late answer after a timeout does not re-open it (EMB-17-003).
   Both answers meet the goal, and an agreement is also taken as given to advance the embargo goals, so for an invitee an agreement ranks above a decline, and a decline above leaving the Invite open.
   The per-participant ratio of Invites answered stays the summary measure of these goals.

   The options are the steps that a participant chooses in the case's joint model, and each participant's agreement to or decline of an embargo Invite that it has not answered.
   An answer changes a desideratum only through the embargo: the CASE_MANAGER does not start an embargo that the Case Owner declined (MSM-07-037), so the Case Owner's answer to a proposal can move a desideratum in the walk (#6677). What the walk leaves out, that any participant's agreement makes publication less likely, is taken as given under ADR-0240's first premise.
2. **An in-play desideratum has a likelihood zone.**
   The likelihood is the chance that the desideratum ends up met from the state after the option, taken from the chance model of ADR-0182, which every desideratum takes from the current model (ADR-0234).
   In that model, every allowed next step is equally likely: the acts of every participant and the events that no participant chooses, such as a public exploit.
   - **Likely**: more than 2/3.
   - **Toss-up**: from 1/3 to 2/3, both ends included.
   - **Unlikely**: less than 1/3.
3. **An in-play desideratum has a move mark.**
   The mark compares the likelihood after the option with the likelihood if the next step is chosen at random from where the case stands (the chance value).
   - **=** when the two are exactly equal.
   - **+** or **−** for any other rise or fall, however small.
   - **++** when the desideratum goes from unlikely to likely, and **−−** when it goes from likely to unlikely.

   The zones and the marks are ordered labels.
   The advice does not average them, add them, or weight them.
   Exact likelihoods are available to a reader who asks for them.

   What an option does to a desideratum is one of four moves, or none.
   - **Meets**: it makes the desideratum met, for good.
   - **Breaks**: it makes the desideratum broken, for good.
   - **Improves odds**: it moves an in-play desideratum to a higher zone than the zone of its chance value, toward met.
   - **Raises risk**: it moves an in-play desideratum to a lower zone than the zone of its chance value, toward broken.

   A later step can undo improved odds or raised risk.
   A rise or fall inside a zone is not a move: it shows only as its + or − mark.
4. **Options are compared desideratum by desideratum.**
   The order of the states is: met, then likely, then toss-up, then unlikely, then broken and no longer applies, which are equal.
   An unknown or not-scored desideratum is shown with its state and is left out of every comparison, so an option does not look better or worse because of an event that nobody can see.
   Option X **beats** option Y when X is at least as good as Y on every desideratum in view and better on at least one.
   Two options where each is better on some desideratum do not beat each other: they are a trade-off.
   The advice shows first the options that no open option beats.
   For each option that another option beats, it names that option and the desiderata on which it does better.
5. **A no-harm option comes first.**
   A no-harm option meets or improves the odds of at least one desideratum in view, breaks none, and raises the risk to none.
   A rise or fall inside a zone shows only as its + or − mark, and it is neither gain nor harm, so the no-harm test reads zones, as the comparison does.
   Among the options that no option beats, the no-harm options come first, and the trade-offs follow, each with what it gives up: what it breaks, then what it raises the risk to.
   The neutral options come last among them: a neutral option moves no desideratum to another state or zone, so it changes nothing the advice judges, though it still changes the case.
   Its marks inside a zone still show, and it is not a no-harm option.
6. **Each option says what has to go right.**
   For each desideratum the option leaves in play, the advice lists the events still needed, sorted by who controls them: the participant in view, another participant, or nobody.
   Where another participant must act, the advice shows "ask that participant to take that action" with the stakes of the action: the desiderata it would meet or improve the odds of, and for whom.
   The suggestion has no score of its own.
7. **One picker sets whose options are shown.**
   It offers the whole case or one participant.
   Every view judges the options on the whole case's desiderata: the advice shows what is good for the case, and a participant's view shows how that participant can contribute to the good of the case.
   The whole-case view is for a person who monitors the case to see whether to intervene, or who reviews the case later to see who did what and when.
   It lists every open option, and the events still needed by who must act, with no ask entries.
   A participant's view lists only the options that the participant controls, with "ask that participant to take that action" entries where another participant must act.
   For example, when vendors A and B have their fix ready and vendor C does not, C's view lists "create the fix" and the views of A and B do not, and the whole-case view shows that vendor C can create a fix.
   Each outcome records whom it concerns: one vendor, every vendor for a desideratum of only shared events, such as public before exploit, or one participant for the goal of an embargo Invite.
   A view shows a shared desideratum in one row for each reading among the vendors' copies, so it shows the desideratum once when every vendor reads it alike.
   Each copy is read on that vendor's own projection of the case, so copies can differ.
   Each row says how many vendors share its reading and names them, so a case with many vendors reads as "73 vendors see this as good, 23 see it as bad", not as a row for each vendor.
   The rows come best reading first.
8. **A hindsight mark grades a step by the options open before it.**
   The step is **not beaten** when no open option beat it, or **beaten** when one did, and the mark names that option and the desiderata on which it would have done better.
   Every mark says what the step gained, the desiderata it met or improved the odds of, and what it lost, the desiderata it broke or raised the risk to, each with its move.
   A step that did both is a trade, whose mark says what it traded for what.
   *Chance* (an event that no participant chooses), *not graded* (with a reason), and *neutral* stay as they are.
9. **One list of what a participant could do next.**
   The list holds the open options and the good practices.
   A **good practice** is an action that changes no state that the chance model holds, such as monitoring for attacks or publishing a detection after the vul is public.
   It has a role that takes it, a reason, and a pattern over one vendor's position.
   An action rule for an action that changes state is no longer a second list.
   It becomes an **expectation**: a test that, at the positions its pattern matches, its option meets or improves the odds of the desiderata it names.
   A failed expectation is reported to a person, because it marks either a wrong expectation or a blind spot of the chance model, such as an embargo's protection (#6492).
10. **A pattern reads one vendor's position.**
    The position is the vendor's report management (RM) state, the vendor's compound case state (CS), the case's embargo management (EM) state, and the vendor's participant embargo consent (PEC) state for the embargo in force and for an open proposal.
    Each part of a pattern names a set of states or matches any state, and the CS part keeps the six-position `vfdpxa` pattern.
    A part that the case reading does not hold is undecided, never matched or unmatched.
    A good practice or an expectation suggests and never forbids: a person can take any open option.
    `CS_ACTION_RULES` stays as it is, equal to its legacy oracle (ADR-0060).
11. **The bands retire after the new comparison is checked.**
    The bands, the layers and the action rules generated from the bands stay in the code until the new comparison passes the validation below.
    They are then removed, with the specs, notes, pages and glossary terms that describe them.

### Consequences

- Good, because the analyst sees, for each desideratum, whether an option secures it, breaks it, or leaves it at risk, and how much.
- Good, because a trade-off between desiderata or between vendors stays visible, and nothing weights it.
- Good, because "met beats in play" makes securing an outcome now and holding out for a better one a visible trade-off.
- Good, because an option that only works when much has to go right shows it: its desiderata stay unlikely, and the list of what has to go right names who must act.
- Good, because coarse zones do not depend on fine differences in a provisional chance model.
- Good, because the analyst gets one list, and a person's judgment still checks the model through the expectations.
- Bad, because with many vendors most options are trade-offs, so the options that no option beats can be many.
- Bad, because the likelihoods treat every participant as random, so they are pessimistic about participants that do their part.
  A future reading that assumes every participant does its part can bound them from above.
- Bad, because two likelihoods in the same zone compare as equal, so the comparison does not see a rise from 0.4 to 0.6.
  The move marks still show it.
- Bad, because the chance model still cannot see that an active embargo protects anything (#6492), and it has no clock, so an embargo extension changes no likelihood (#6893).
- Good, because a participant with no vendor path, such as a reporter, has a goal of its own for each embargo Invite it must answer, so its answers count in the advice (Epic #6461).
- Neutral, because the case cannot yet say which vendor depends on which, so the advice cannot yet suggest asking an upstream vendor for its fix (#7116).

## Validation

Before the bands are removed, the eight pathology cases of #6450 (P1 to P8, `test/measure/advice/pathologies.py`) run against the new comparison.
Each case states the result that the new comparison must give, and the results are recorded on a page beside the spike record.
Tests hold the zone boundaries (1/3 and 2/3 are toss-up), the move marks (any change that is not zero is at least a + or a −), the order of the states, and the no-harm test against cases built for each rule.
A result that overturns a rule above changes this record.

## Pros and Cons of the Options

### Keep the bands, and show reachable outcomes beside them

- Good, because the bands and their tests already exist.
- Bad, because the order on the page still comes from a sum that hides a trade-off inside one vendor.
- Bad, because the reachable outcomes are notes that the analyst must find, while the band sets the order.

### Judge each option desideratum by desideratum, and compare options by those states

- Good, because each rule above has a fixed meaning at every point in a case.
- Good, because it uses no weights.
- Bad, because the page shows more marks than one band per option.

### The same, with likelihoods that assume every participant plays its best for the case

- Good, because the number is then only the risk from events that no participant chooses.
- Bad, because it assumes away the part that has to go right: an option that needs three vendors to deliver looks safe.
- Bad, because it needs a plan for the case, and the best plan for one desideratum can be the worst for another.

### One case score

- Good, because one number orders every option.
- Bad, because ADR-0200 showed that each way to combine vendors into one number advises against the case in some pathology case (#6450).

## More Information

Decided by the maintainer in the interview on case advice of 2026-12-08, and the one picker of rule 7 on 2026-12-09 (#7155).
This record supersedes [ADR-0200](archived/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md) and [ADR-0216](archived/0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md).
The chance model is [ADR-0182](0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md), with every desideratum taking its chance from the current model ([ADR-0234](0234-every-desideratum-takes-chance-from-the-current-model-the-2021-twelve-included.md)), and the shadow is [ADR-0190](0190-shadow-mode-is-a-standalone-read-only-advisor-that-translates-a-case-on-request.md).
The work is under Epic #7114, starting from Idea #7115.
