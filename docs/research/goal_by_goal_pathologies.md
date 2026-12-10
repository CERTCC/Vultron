---
stakeholder_type: [process-researcher]
level: 500
page_type: explanation
subject: neutral
description: >
  The results of the pathology cases P1 to P8 under the goal-by-goal comparison of case advice, which judges each open option desideratum by desideratum.
---

# Goal-by-Goal Advice Against the Pathology Cases

{% include-markdown "../includes/not_normative.md" %}

This page records how the goal-by-goal comparison of case advice does on the eight pathology cases, P1 to P8.
The spike of issue [#6450](https://github.com/CERTCC/Vultron/issues/6450){:target="_blank"} wrote these cases for the option bands, and [Option Bands Against Pathology Cases](option_bands.md) records that spike.
[ADR-0235](../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) replaces the bands with the goal-by-goal comparison, and it keeps the bands until the comparison passes these cases.
This page is that check.

Read [Option Bands Against Pathology Cases](option_bands.md) first: this page uses its cases and its chance model.

---

## The comparison

For each open option and each desideratum of the case, the advice gives the state of the desideratum after the option.
The state is one of six: met, broken, in play, no longer applies, unknown, or not scored.
A desideratum in play also gets a likelihood zone and a move mark.

- The **likelihood** is the chance that the desideratum ends up met, among the futures that enter its scope.
- The **zone** is unlikely below 1/3, a toss-up from 1/3 to 2/3, and likely above 2/3.
- The **move mark** compares the likelihood with the chance value, the likelihood if the next step is left to chance.
  The mark is `=` for no change, `+` or `−` for a rise or a fall, and `++` or `−−` for a move from unlikely to likely or back.

An option **gains** on a desideratum that it meets, or whose odds it improves by moving it to a higher zone.
It **loses** on one that it breaks, or whose risk it raises by moving it to a lower zone.
A rise or fall inside a zone shows only as its mark, and a desideratum that no longer applies is neither a gain nor a loss.

Options are compared desideratum by desideratum, in this order: met, likely, toss-up, unlikely, then broken and no longer applies, which are equal.
Option X **beats** option Y when X is at least as good as Y on every desideratum of the case and better on one.
A **no-harm option** meets or improves the odds of at least one desideratum, breaks none, and raises the risk to none.
A move inside a zone shows only as its `+` or `−` mark, and it is neither gain nor harm.
The advice shows the options that no option beats first, the no-harm options before the trade-offs.
A **neutral option** is one that no option beats and that moves no desideratum to another state or zone: it changes nothing the advice judges, though it still changes the case.
Its marks inside a zone still show.
The neutral options follow the trade-offs.
Then it shows each beaten option, with the options that beat it.

!!! info "In the reference implementation"

    The comparison is in `vultron/measure/advice/judgment.py`, who controls each needed event is in `vultron/measure/advice/needed.py`, and the zones and marks are in `vultron/measure/advice/goals.py`.
    The state after an option comes from the same classifier that gives a case's standing, at the point where the case stands, extended by the option.
    Every likelihood is an exact fraction, so 1/3 and 2/3 are in the toss-up zone.

---

## The restated pathologies

Each pathology of the spike is restated for the new comparison.
An *end* desideratum is one whose theme is not Embargo, as in the bands.

| Pathology | The comparison must give this |
|---|---|
| P1 | An option that notifies a vendor is never beaten. It gains on a desideratum of that vendor and loses on none of that vendor's desiderata. |
| P2 | Among the coordinator's options, publication now does not beat the embargo extension and is not shown above it. |
| P3 | Each desideratum that an option breaks or raises the risk to is in what the option gives up, with its vendor. |
| P4 | An option that beats a no-harm option is a no-harm option too. |
| P5 | An early end of the embargo loses on a desideratum of each vendor whose desiderata it changes. |
| P6 | An option that gains on nothing is not a no-harm option, and a no-harm option beats it when one is open. In the case with three coordinator options, no option is no-harm. |
| P7 | An option that gains on an end desideratum and loses on none is shown above each option that moves only embargo desiderata. |
| P8 | An option that a no-harm option beats is shown below each option that no option beats, and it names each option that beats it. |

---

## Results

The cases are the nine cases of the spike.
Each row gives the number of cases that fail, and the number of cases that give the pathology something to test.
The last column says whether a case built for the pathology holds or fails, for a pathology that no case of the nine tests, and says none for the others.

| Pathology | Cases that fail | Cases that test it | Built case |
|---|---|---|---|
| P1 | 4 | 4 | none |
| P2 | 5 | 5 | none |
| P3 | 0 | 9 | none |
| P4 | 0 | 0 | holds |
| P5 | 0 | 5 | none |
| P6 | 0 | 9 | none |
| P7 | 0 | 8 | none |
| P8 | 0 | 8 | none |

The test `test/measure/advice/test_goal_pathologies.py` records the failed cases by name, with the requirement that each failure challenges.

### What the comparison fails

**P1** fails in each of the four cases with an unaware vendor.
The completion goal of [ADR-0229](../adr/0229-a-close-is-judged-against-the-closers-completion-events.md) orders public awareness before the vendor's close.
From a point where the vendor is unaware, chance's next step can be public awareness, which meets that ordering before the vendor can close.
A notice lets the vendor close before public awareness, so it lowers the vendor's completion goal against its chance value.
The notice still meets the vendor's $\evV \prec \evP$, so no option beats it.
The failure challenges SHD-03-016, the rule that takes each desideratum's chance value from the next step that chance takes.

**P2** fails in each of the five cases with an active embargo.
In the chance model, an embargo extension changes no likelihood (#6492), so the extension moves no desideratum to another state or zone.
In the two cases with an unaware vendor, the notice to that vendor gains on its desiderata and loses on none, so it beats the extension.
In the other three cases, no option beats the extension, so it is a neutral option.
Publication now is a trade-off that no option beats.
Thus the advice shows publication now above the extension: above a beaten option in two cases, and above a neutral option in three.
The failure challenges SHD-03-011, the rule that puts the trade-offs before the neutral options and each beaten option after every option that no option beats.
The bands failed P2 for the same blind spot of the chance model, in another case.

### What the comparison passes

- **P4.** No case of the corpus tests P4: no option of the nine cases beats a no-harm option.
  A search of every point of a one-vendor case up to nine steps from its start found none either.
  A case built for it holds.
  In it, an option meets one desideratum and lowers another inside its zone, and it beats a no-harm option that raises the first desideratum from a toss-up to likely.
  The fall inside a zone is no harm, so the option that beats the no-harm option is no-harm too.
- **P5.** An early end of the embargo breaks $\evExOwn \prec \evP$ for each vendor.
  It also takes $\evF_i \prec \evExOwn$ out of each vendor's reach, which is not a loss.
- **P6.** Deferring or closing an accepted report, and an embargo extension, gain on nothing.
  A fix, a deployment, or a notice beats each of them.
  In the case with three coordinator options, publication now is a trade-off, the extension is a neutral option, and the early end of the embargo is beaten.
- **P7.** Each fix, deployment and notice is a no-harm option.
  An embargo proposal and an end of the embargo on its own terms are trade-offs, and an early end of the embargo is beaten.
- **P3.** What each option gives up is exactly what the readings show it breaks, or moves to a lower zone than the zone of its chance value.
- **P8.** Each option that a no-harm option beats comes after every option that no option beats, and names each option that beats it.

---

## Limits

- The limits of the spike apply: the chance model cannot see an embargo's protection (#6492), and the cases are synthetic.
- The comparison reads every desideratum of every vendor as one list, so a desideratum of only shared events, such as $\evP \prec \evX$, is judged once for each vendor.

---

## How to run the check

The restated pathologies are in `test/measure/advice/goal_pathologies.py`.
Run `uv run pytest test/measure/advice/test_goal_pathologies.py` to run them.
