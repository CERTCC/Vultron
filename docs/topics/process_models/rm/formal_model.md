---
stakeholder_type: [platform-developer, process-researcher]
level: 400
page_type: explanation
subject: protocol
description: >
  The formal definition of the RM model, including the state subsets used on the Model Interactions pages.
---

# RM Formal Model

{% include-markdown "../../../includes/specification_governs.md" %}

This page defines the Report Management (RM) process as a deterministic finite automaton (DFA).
It is for readers who want the formal model behind the [RM process model](index.md).
The RM process model describes each state and transition in practitioner terms.
The [formal protocol](../../../reference/formal_protocol/index.md) builds on the definitions given here.

The normative RM states and transitions are specified in [§6 Report Management (RM) State Machine in the Vultron Protocol Specification](../../../reference/vultron-spec/tracking-models.md#6-report-management-rm-state-machine-n).
The states table in [§6.1 States](../../../reference/vultron-spec/tracking-models.md#61-states) and the transitions table in [§6.2 Transitions and Guards](../../../reference/vultron-spec/tracking-models.md#62-transitions-and-guards) are the authority.
This page restates them in DFA notation.
It also adds four items that the specification does not have:

- the symbol set
- a right-linear grammar
- the shortest possible histories
- a set of named state subsets that other process-model pages use

---

## The DFA notation

{% include-markdown "../_dfa_notation_definition.md" %}

A DFA is a 5-tuple of states, an initial state, a set of final states, a set of input symbols, and a transition function.
The inset at right defines each element.
The sections below give each element for the RM process in turn.

## RM states

???+ note inline end "RM States $\mathcal{Q}^{rm}$ Defined"

    $\begin{split}
        \mathcal{Q}^{rm} = \{ & \underline{S}tart, \\
                              & \underline{R}eceived,\\
                              & \underline{I}nvalid, \\
                              & \underline{V}alid, \\
                              & \underline{A}ccepted, \\
                              & \underline{D}eferred, \\
                              & \underline{C}losed \}
        \end{split}$

The RM DFA has seven states, shown at right.
The underlined capital letter of each state name is its shorthand, so *Received* is *R* and *Closed* is *C*.
Each Participant in a case has its own RM state.
The [RM process model](index.md#rm-states) describes what each state means for a Participant.

## Start and end states

???+ note "RM Start and End States ($q^{rm}_0, \mathcal{F}^{rm}$) Defined"

    The RM process starts in the _Start_ state.

    $$q^{rm}_0 = Start$$

    The RM process ends in the _Closed_ state.

    $$\mathcal{F}^{rm} = \{Closed\}$$

*Start* is a placeholder for a report the Participant has not yet received.
It helps to model coordination among several Participants.
In such coordination, one Participant already holds a report that another Participant has not yet seen.

## RM symbols

???+ note inline end "RM Symbols ($\Sigma^{rm}$) Defined"

    $\begin{align*}
      \Sigma^{rm} = \{ & \underline{r}eceive, \\
                       & \underline{v}alidate, \\
                       & \underline{i}nvalidate, \\
                       & \underline{a}ccept, \\
                       & \underline{d}efer, \\
                       & \underline{c}lose \}
    \end{align*}$

The actions a Participant performs in the RM process are the symbols of the DFA.
There are six, shown at right, each abbreviated by its underlined lowercase letter.
They are the triggers of the transitions table in the specification.
Each symbol corresponds to an RM protocol message:

- receipt of a Report Submission (RS)
- Report Validated (RV)
- Report Invalidated (RI)
- Report/Case Accepted (RA)
- Report/Case Deferred (RD)
- Report Closed (RC)

The [formal protocol messages](../../../reference/formal_protocol/messages.md) page defines those messages.

## RM transition function

???+ note inline end "RM Transition Function ($\delta^{rm}$) Defined"

    $$\delta^{rm} =
    \begin{cases}
    S & \to rR \\
    R & \to vV~|~iI~|~cC \\
    I & \to vV~|~cC \\
    V & \to aA~|~dD \\
    A & \to dD~|~cC \\
    D & \to aA~|~cC \\
    C & \to \epsilon \\
    \end{cases}$$

The transition function is written at right as a right-linear grammar.
Each production reads as "from this state, this symbol leads to that state".
For example, $R \to vV~|~iI~|~cC$ says that a *Received* report moves to *Valid* on *validate*, to *Invalid* on *invalidate*, and to *Closed* on *close*.
A report closes from *Received*, *Invalid*, *Accepted*, or *Deferred*, but never from *Valid*.
When a Participant decides that a report is valid, the Participant accepts or defers the report before closing it.

The grammar has one production alternative for each of the twelve transitions in the transitions table of the specification, and no others.
The [RM state machine diagram](index.md#rm-state-transitions) shows the same transitions.

## Possible RM histories

The strings the grammar generates are the possible sequences of actions one Participant can take on one report.
There are 16 such strings of length seven or less: *rc*, *ric*, *rvac*, *rvdc*, *rivac*, *rivdc*, *rvadc*, *rvdac*, *rivadc*, *rivdac*, *rvadac*, *rvdadc*, *rivadac*, *rivdadc*, *rvadadc*, and *rvdadac*.

Longer strings only add *defer*–*accept* (*da*) or *accept*–*defer* (*ad*) cycles before closure (*c*).
RM processes are usually short, and Participants tend to avoid frequent starts and stops.
We therefore expect most reports to follow one of the strings above.
We expect the remaining reports to follow small extensions of them.

!!! tip "See also"

    A [reward function](../../measuring_cvd/origins/reward_criteria_2022.md) for evaluating RM strings is discussed as future work.

## The RM DFA fully defined

!!! note "RM DFA Fully Defined"

    Taken in combination, the full definition of the RM DFA is as follows:

    $$  RM =
        \begin{pmatrix}
                \begin{aligned}
                    \mathcal{Q}^{rm} = & \{ S,R,I,V,A,D,C \} \\
                    q^{rm}_0 = & S  \\
                    \mathcal{F}^{rm} = & \{ C \} \\
                    \Sigma^{rm} = & \{ r,i,v,a,d,c \} \\
                    \delta^{rm} = &
                        \begin{cases}
                            S \to & rR \\
                            R \to & vV~|~iI~|~cC \\
                            I \to & vV~|~cC \\
                            V \to & aA~|~dD \\
                            A \to & dD~|~cC \\
                            D \to & aA~|~cC \\
                            C \to & \epsilon \\
                        \end{cases}
                \end{aligned}
        \end{pmatrix}$$

## RM state subsets

Other process-model pages refer to groups of RM states by name.
The subsets below define those names.

???+ note "RM State Subsets Defined"

    $$  \begin{align}
            Open &= \{ R,I,V,D,A \} \\
            Valid~Yet~Unclosed &= \{ V,D,A \} \\
            Potentially~Valid~Yet~Unclosed &= \{ R,V,D,A\} \\
            Active &= \{ R,V,A \} \\
            Inactive &= \{ I,D,C \}
        \end{align}$$

Two of these subsets have direct counterparts in the reference implementation.
*Active* is `RM_ACTIVE`, and *Valid Yet Unclosed* is `RM_VALIDATED`, both in `vultron/core/states/rm.py`.
The [RM and EM interactions](../model_interactions/rm_em.md) page uses these subsets to say when embargo negotiation may proceed.
