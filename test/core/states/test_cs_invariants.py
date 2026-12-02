#!/usr/bin/env python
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

"""Tests for `vultron.core.states.cs_invariants`.

The exhaustive tests here are the regression anchor for the re-expression of
the legacy `vultron.core.case_states` rules against the current enum models
(issue #2237, ADR-0060).  They compare the new implementation against the
legacy string-pattern implementation over the *whole* state space — 64
candidate states, 32x32 candidate transitions, and all 720 event
permutations — so any drift between the two is caught immediately, and the
legacy module can be retired only once these comparisons are deliberately
removed.
"""

from itertools import permutations

import pytest

from vultron.core.case_states.validations import (
    is_valid_history as legacy_is_valid_history,
    is_valid_state as legacy_is_valid_state,
    is_valid_transition as legacy_is_valid_transition,
)
from vultron.core.states.cs import (
    CS,
    CS_d,
    CS_pxa,
    CS_vf,
    PXA_Trigger,
    is_valid_d_transition,
    is_valid_pxa_transition,
    is_valid_vf_transition,
    is_vf_vendor_aware,
)
from vultron.core.states.cs_invariants import (
    CS_EVENT_TO_PXA_TRIGGER,
    CS_EVENTS,
    PXA_EVENTS,
    VFD_EVENTS,
    CSEvent,
    apply_cs_event,
    cs_dimensions,
    cs_from_dimensions,
    cs_transition_event,
    ensure_valid_cs_history,
    ensure_valid_cs_transition,
    is_ephemeral_cs_state,
    is_valid_cs_history,
    is_valid_cs_history_prefix,
    is_valid_cs_transition,
    next_cs_states,
    replay_cs_history,
    required_next_cs_events,
    valid_cs_histories,
)
from vultron.errors import (
    ValidationError as LegacyValidationError,
    VultronInvalidStateTransitionError,
    VultronValidationError,
)

# --- helpers ---------------------------------------------------------------


def _all_candidate_state_strings() -> list[str]:
    """Every one of the 2**6 vfdpxa letter combinations, valid or not."""
    combos = []
    for i in range(2**6):
        bits = format(i, "06b")
        combos.append(
            "".join(
                letter.upper() if bit == "1" else letter
                for letter, bit in zip("vfdpxa", bits, strict=False)
            )
        )
    return combos


def _legacy_valid_states() -> set[str]:
    valid = set()
    for candidate in _all_candidate_state_strings():
        try:
            legacy_is_valid_state(candidate)
        except LegacyValidationError:
            continue
        valid.add(candidate)
    return valid


def _legacy_valid_transitions() -> set[tuple[str, str]]:
    states = sorted(_legacy_valid_states())
    edges = set()
    for src in states:
        for dst in states:
            try:
                legacy_is_valid_transition(src, dst)
            except LegacyValidationError:
                continue
            edges.add((src, dst))
    return edges


def _legacy_valid_histories() -> set[str]:
    valid = set()
    for perm in permutations("VFDPXA"):
        history = "".join(perm)
        try:
            legacy_is_valid_history(history)
        except LegacyValidationError:
            continue
        valid.add(history)
    return valid


def _as_string(history: tuple[CSEvent, ...]) -> str:
    return "".join(event.value for event in history)


# --- CSEvent ---------------------------------------------------------------


def test_cs_events_are_canonical_order() -> None:
    assert _as_string(CS_EVENTS) == "VFDPXA"


def test_event_dimension_partition() -> None:
    assert set(CS_EVENTS) == VFD_EVENTS | PXA_EVENTS
    assert not VFD_EVENTS & PXA_EVENTS


def test_event_trigger_maps_cover_their_dimensions() -> None:
    assert set(CS_EVENT_TO_PXA_TRIGGER) == PXA_EVENTS
    assert set(CS_EVENT_TO_PXA_TRIGGER.values()) == set(PXA_Trigger)


@pytest.mark.parametrize(
    ("event", "trigger"),
    [
        (CSEvent.P, PXA_Trigger.P),
        (CSEvent.X, PXA_Trigger.X),
        (CSEvent.A, PXA_Trigger.A),
    ],
)
def test_pxa_trigger_map_pairs_by_letter(
    event: CSEvent, trigger: PXA_Trigger
) -> None:
    assert CS_EVENT_TO_PXA_TRIGGER[event] is trigger


# --- compound state validity ----------------------------------------------


@pytest.mark.spec("CSB-17-001")
def test_cs_enum_is_exactly_the_legacy_valid_state_set() -> None:
    """The 32 CS members are the legacy model's 32 valid states.

    This is the state-validity rule (`vF` and `fD` are impossible) expressed
    structurally: the CS state names encode all 6 bits, and invalid combos
    like `vFd` cannot appear because `CS_vf` has no such member.
    """
    assert {state.name for state in CS} == _legacy_valid_states()


@pytest.mark.spec("CSB-17-001")
def test_cs_has_32_states() -> None:
    assert len(list(CS)) == 32


@pytest.mark.spec("CSB-17-006")
@pytest.mark.spec("CSB-17-007")
def test_impossible_vfd_combinations_are_not_constructible() -> None:
    """CS state names never have F without V, or D without F.

    The 32 valid CS states are encoded in the enum names: 'vf', 'Vf', 'VF'
    as the first two characters, 'd'/'D' as the third.  Invalid combos like
    'fD' (fix without vendor) or 'vD' cannot appear by construction.
    """
    for state in CS:
        name = state.name  # e.g. "VFDpxa"
        vendor_aware = name[0].isupper()
        fix_ready = name[1].isupper()
        fix_deployed = name[2].isupper()
        assert not (fix_ready and not vendor_aware)
        assert not (fix_deployed and not fix_ready)


def test_dimension_round_trip() -> None:
    for state in CS:
        assert cs_from_dimensions(*cs_dimensions(state)) is state


@pytest.mark.spec("CSB-17-001")
def test_cs_from_dimensions_covers_the_full_cross_product() -> None:
    states = {
        cs_from_dimensions(vf_state, d_state, pxa_state)
        for vf_state in CS_vf
        for d_state in CS_d
        for pxa_state in CS_pxa
        if not (vf_state == CS_vf.vf and d_state == CS_d.D)
        if not (vf_state == CS_vf.Vf and d_state == CS_d.D)
    }
    assert states == set(CS)


@pytest.mark.spec("CSB-17-001")
@pytest.mark.parametrize(
    ("vf_state", "d_state"),
    [
        (CS_vf.vf, CS_d.D),
        (CS_vf.Vf, CS_d.D),
    ],
)
def test_cs_from_dimensions_raises_for_impossible_vfd_combos(
    vf_state: CS_vf, d_state: CS_d
) -> None:
    with pytest.raises(KeyError):
        cs_from_dimensions(vf_state, d_state, CS_pxa.pxa)


# --- ephemeral states -----------------------------------------------------


@pytest.mark.spec("CSB-17-003")
def test_ephemeral_states_are_the_twelve_vp_and_px_states() -> None:
    ephemeral = {state.name for state in CS if is_ephemeral_cs_state(state)}
    expected = {
        state.name
        for state in CS
        # vP: public aware, vendor unaware
        if (state.name[3] == "P" and state.name[0] == "v")
        # pX: exploit public, public unaware
        or (state.name[4] == "X" and state.name[3] == "p")
    }
    assert ephemeral == expected
    assert len(ephemeral) == 12


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (CS.vfdPxa, {CSEvent.V}),
        (CS.vfdPXA, {CSEvent.V}),
        (CS.vfdpXa, {CSEvent.P}),
        (CS.VFDpXA, {CSEvent.P}),
        (CS.vfdpxa, set()),
        (CS.VfdPxa, set()),
        (CS.VFDPXA, set()),
    ],
)
@pytest.mark.spec("CSB-17-003")
@pytest.mark.spec("CSB-17-009")
@pytest.mark.spec("CSB-17-012")
def test_required_next_cs_events(state: CS, expected: set[CSEvent]) -> None:
    assert required_next_cs_events(state) == frozenset(expected)


@pytest.mark.spec("CSB-17-003")
def test_the_two_ephemeral_rules_are_mutually_exclusive() -> None:
    """vP requires P set; pX requires P unset — they cannot both apply."""
    for state in CS:
        required = required_next_cs_events(state)
        assert len(required) <= 1


@pytest.mark.spec("CSB-17-003")
def test_ephemeral_states_have_exactly_one_successor() -> None:
    for state in CS:
        if is_ephemeral_cs_state(state):
            assert len(next_cs_states(state)) == 1


# --- transition validity --------------------------------------------------


@pytest.mark.spec("CSB-17-002")
def test_transition_set_matches_legacy_exactly() -> None:
    """The re-expressed transition rule admits the legacy model's 58 edges."""
    new_edges = {
        (src.name, dst.name)
        for src in CS
        for dst in CS
        if is_valid_cs_transition(src, dst)
    }
    assert new_edges == _legacy_valid_transitions()


@pytest.mark.spec("CSB-17-002")
def test_there_are_58_valid_transitions() -> None:
    count = sum(
        1 for src in CS for dst in CS if is_valid_cs_transition(src, dst)
    )
    assert count == 58


def _satisfies_structural_conditions(src: CS, dst: CS) -> bool:
    """Conditions 1-3 of CSB-17-002, *without* the ephemeral rule (condition 4).

    Distance-1, monotone, and permitted by the changed dimension's own table —
    but indifferent to whether *src* is ephemeral.
    """
    if src is dst:
        return False
    event = cs_transition_event(src, dst)
    if event is None:
        return False

    src_vf, src_d, src_pxa = cs_dimensions(src)
    dst_vf, dst_d, dst_pxa = cs_dimensions(dst)
    if event in VFD_EVENTS:
        if src_pxa is not dst_pxa:
            return False
        if event == CSEvent.D:
            return src_vf is dst_vf and is_valid_d_transition(src_d, dst_d)
        return src_d is dst_d and is_valid_vf_transition(src_vf, dst_vf)
    return (
        src_vf is dst_vf
        and src_d is dst_d
        and is_valid_pxa_transition(src_pxa, dst_pxa)
    )


@pytest.mark.spec("CSB-17-002")
def test_structural_conditions_alone_admit_72_transitions() -> None:
    """Pins CSB-17-002's attribution of the 72 -> 58 reduction.

    The 58 figure needs all four conditions. Conditions 1-3 alone admit 72;
    the ephemeral rule of CSB-17-003 removes the other 14. CSB-17-002's
    statement restates both counts, and a restated count next to a
    requirement reference drifts silently unless something asserts it
    (see `20260812-restated-counts-in-spec-cross-references-drift.md`).
    """
    structural = {
        (src, dst)
        for src in CS
        for dst in CS
        if _satisfies_structural_conditions(src, dst)
    }
    valid = {
        (src, dst)
        for src in CS
        for dst in CS
        if is_valid_cs_transition(src, dst)
    }

    assert len(structural) == 72
    assert len(valid) == 58

    # The 14 removed edges all leave an ephemeral state by the wrong event.
    assert valid < structural
    assert all(is_ephemeral_cs_state(src) for src, _ in structural - valid)


@pytest.mark.spec("CSB-17-002")
def test_every_transition_changes_exactly_one_dimension() -> None:
    for src in CS:
        for dst in next_cs_states(src):
            assert cs_transition_event(src, dst) is not None


@pytest.mark.spec("CSB-17-002")
@pytest.mark.spec("CSB-17-014")
def test_transitions_are_monotone() -> None:
    """No transition ever un-sets a bit; CS events are irreversible."""
    for src in CS:
        for dst in next_cs_states(src):
            for before, after in zip(src.name, dst.name, strict=False):
                assert not (before.isupper() and after.islower())


def test_null_transition_rejected_by_default_and_allowed_when_asked() -> None:
    assert not is_valid_cs_transition(CS.Vfdpxa, CS.Vfdpxa)
    assert is_valid_cs_transition(CS.Vfdpxa, CS.Vfdpxa, allow_null=True)


def test_ensure_valid_cs_transition_allows_null_when_asked() -> None:
    ensure_valid_cs_transition(CS.Vfdpxa, CS.Vfdpxa, allow_null=True)


@pytest.mark.spec("CSB-17-002")
@pytest.mark.parametrize(
    ("src", "dst"),
    [
        (CS.vfdpxa, CS.Vfdpxa),  # V
        (CS.Vfdpxa, CS.VFdpxa),  # F
        (CS.VFdpxa, CS.VFDpxa),  # D
        (CS.Vfdpxa, CS.VfdPxa),  # P
        (CS.VfdPxa, CS.VfdPXa),  # X
        (CS.VfdPxa, CS.VfdPxA),  # A
        (CS.vfdPxa, CS.VfdPxa),  # ephemeral vP resolved by V
        (CS.vfdpXa, CS.vfdPXa),  # ephemeral pX resolved by P
    ],
)
def test_valid_transitions(src: CS, dst: CS) -> None:
    assert is_valid_cs_transition(src, dst)
    ensure_valid_cs_transition(src, dst)


@pytest.mark.spec("CSB-17-002")
@pytest.mark.spec("CSB-17-008")
@pytest.mark.spec("CSB-17-013")
@pytest.mark.parametrize(
    ("src", "dst", "reason"),
    [
        (CS.Vfdpxa, CS.vfdpxa, "not monotone"),
        (CS.vfdpxa, CS.VfdPxa, "two dimensions change"),
        (CS.vfdpxa, CS.VFdpxa, "F requires V first"),
        (CS.Vfdpxa, CS.VFDpxa, "F and D cannot both fire at once"),
        (CS.vfdpxa, CS.VFDPXA, "everything changes at once"),
        (CS.vfdPxa, CS.vfdPxA, "vP requires V next"),
        (CS.vfdPxa, CS.vfdPXa, "vP requires V next"),
        (CS.vfdpXa, CS.vfdpXA, "pX requires P next"),
        (CS.VFDpXa, CS.VFDpXA, "pX requires P next"),
    ],
)
def test_invalid_transitions(src: CS, dst: CS, reason: str) -> None:
    assert not is_valid_cs_transition(src, dst), (
        f"{src.name} -> {dst.name} should be rejected: {reason}"
    )
    with pytest.raises(VultronInvalidStateTransitionError):
        ensure_valid_cs_transition(src, dst)


@pytest.mark.spec("CSB-17-013")
def test_ephemeral_rejection_message_names_the_required_event() -> None:
    with pytest.raises(VultronInvalidStateTransitionError) as exc_info:
        ensure_valid_cs_transition(CS.vfdpXa, CS.vfdpXA)
    message = str(exc_info.value)
    assert "ephemeral" in message
    assert "'P'" in message


def test_terminal_state_has_no_successors() -> None:
    assert next_cs_states(CS.VFDPXA) == ()


def test_initial_state_successors() -> None:
    """From vfdpxa only V, P, X and A can fire — F and D need prerequisites."""
    events = {
        cs_transition_event(CS.vfdpxa, dst)
        for dst in next_cs_states(CS.vfdpxa)
    }
    assert events == {CSEvent.V, CSEvent.P, CSEvent.X, CSEvent.A}


def test_cs_transition_event_returns_none_for_non_unit_diffs() -> None:
    assert cs_transition_event(CS.vfdpxa, CS.vfdpxa) is None
    assert cs_transition_event(CS.vfdpxa, CS.VfdPxa) is None


def test_cs_transition_event_identifies_the_changed_dimension() -> None:
    assert cs_transition_event(CS.vfdpxa, CS.Vfdpxa) is CSEvent.V
    assert cs_transition_event(CS.vfdpxa, CS.vfdpxA) is CSEvent.A


# --- apply_cs_event -------------------------------------------------------


def test_apply_cs_event_advances_the_state() -> None:
    assert apply_cs_event(CS.vfdpxa, CSEvent.V) is CS.Vfdpxa
    assert apply_cs_event(CS.Vfdpxa, CSEvent.F) is CS.VFdpxa
    assert apply_cs_event(CS.vfdpXa, CSEvent.P) is CS.vfdPXa


def test_apply_cs_event_agrees_with_the_transition_predicate() -> None:
    for state in CS:
        for event in CS_EVENTS:
            try:
                result = apply_cs_event(state, event)
            except VultronInvalidStateTransitionError:
                assert not any(
                    cs_transition_event(state, dst) is event
                    for dst in next_cs_states(state)
                )
                continue
            assert is_valid_cs_transition(state, result)
            assert cs_transition_event(state, result) is event


@pytest.mark.spec("CSB-17-002")
@pytest.mark.spec("CSB-17-014")
def test_apply_cs_event_rejects_a_repeated_event() -> None:
    with pytest.raises(VultronInvalidStateTransitionError, match="already"):
        apply_cs_event(CS.Vfdpxa, CSEvent.V)


@pytest.mark.spec("CSB-17-002")
@pytest.mark.spec("CSB-17-008")
def test_apply_cs_event_rejects_an_unmet_prerequisite() -> None:
    with pytest.raises(
        VultronInvalidStateTransitionError, match="prerequisite"
    ):
        apply_cs_event(CS.vfdpxa, CSEvent.F)


@pytest.mark.spec("CSB-17-013")
def test_apply_cs_event_rejects_a_violated_ephemeral_rule() -> None:
    with pytest.raises(VultronInvalidStateTransitionError, match="ephemeral"):
        apply_cs_event(CS.vfdpXa, CSEvent.A)


def test_apply_cs_event_reports_the_nearest_blocker_when_several_apply() -> (
    None
):
    """F from vfdpXa is blocked twice over: pX is ephemeral *and* V is unmet.

    The message names the ephemeral rule, because that is the constraint the
    caller has to satisfy first.
    """
    with pytest.raises(VultronInvalidStateTransitionError) as excinfo:
        apply_cs_event(CS.vfdpXa, CSEvent.F)

    message = str(excinfo.value)
    assert "ephemeral" in message
    assert "prerequisite" not in message
    # Both blockers really are live, so this is a precedence choice, not luck.
    assert required_next_cs_events(CS.vfdpXa) == frozenset({CSEvent.P})
    assert not is_vf_vendor_aware(cs_dimensions(CS.vfdpXa)[0])


# --- history validity -----------------------------------------------------


@pytest.mark.spec("CSB-17-004")
def test_valid_histories_match_legacy_exactly() -> None:
    """The causal replay admits exactly the legacy model's 70 histories.

    This is the equivalence proof for `is_valid_history`: the legacy
    permutation-ordering formulation and the replay-through-transitions
    formulation accept the same set.
    """
    new = {_as_string(history) for history in valid_cs_histories()}
    assert new == _legacy_valid_histories()


@pytest.mark.spec("CSB-17-004")
def test_there_are_70_valid_histories() -> None:
    assert len(valid_cs_histories()) == 70


@pytest.mark.spec("CSB-17-004")
def test_valid_histories_are_distinct() -> None:
    histories = valid_cs_histories()
    assert len(set(histories)) == len(histories)


@pytest.mark.spec("CSB-17-004")
def test_is_valid_cs_history_agrees_with_legacy_on_every_permutation() -> None:
    legacy = _legacy_valid_histories()
    for perm in permutations(CS_EVENTS):
        assert is_valid_cs_history(list(perm)) == (_as_string(perm) in legacy)


@pytest.mark.spec("CSB-17-004")
def test_is_valid_cs_history_agrees_with_valid_cs_histories() -> None:
    enumerated = set(valid_cs_histories())
    for perm in permutations(CS_EVENTS):
        assert is_valid_cs_history(list(perm)) == (perm in enumerated)


@pytest.mark.spec("CSB-17-004")
@pytest.mark.parametrize(
    "history",
    [
        "VFDPXA",
        "VPFXDA",
        "PVFDXA",  # V immediately follows P
        "VFXPDA",  # P immediately follows X
        "AVFDPX",
    ],
)
def test_accepted_histories(history: str) -> None:
    events = [CSEvent(char) for char in history]
    assert is_valid_cs_history(events)
    ensure_valid_cs_history(events)


@pytest.mark.spec("CSB-17-004")
@pytest.mark.parametrize(
    ("history", "reason"),
    [
        ("FVDPXA", "V must precede F"),
        ("VDFPXA", "F must precede D"),
        ("VFDXAP", "P must precede X or immediately follow it"),
        ("PAVFDX", "V must precede P or immediately follow it"),
        ("XAPVFD", "P must immediately follow X"),
    ],
)
def test_rejected_histories(history: str, reason: str) -> None:
    events = [CSEvent(char) for char in history]
    assert not is_valid_cs_history(events), (
        f"{history} should be rejected: {reason}"
    )
    with pytest.raises(
        (VultronValidationError, VultronInvalidStateTransitionError)
    ):
        ensure_valid_cs_history(events)


@pytest.mark.spec("CSB-17-004")
def test_every_valid_history_reaches_the_terminal_state() -> None:
    for history in valid_cs_histories():
        assert replay_cs_history(history) is CS.VFDPXA


@pytest.mark.spec("CSB-17-005")
def test_is_valid_cs_history_rejects_incomplete_and_repeated_sequences() -> (
    None
):
    assert not is_valid_cs_history([CSEvent.V, CSEvent.F])
    assert not is_valid_cs_history([CSEvent.V] * 6)


def test_ensure_valid_cs_history_reports_missing_events() -> None:
    with pytest.raises(VultronValidationError, match="missing"):
        ensure_valid_cs_history([CSEvent.V, CSEvent.F, CSEvent.D])


def test_ensure_valid_cs_history_reports_repeated_events() -> None:
    with pytest.raises(VultronValidationError, match="more than once"):
        ensure_valid_cs_history([CSEvent.V, CSEvent.V])


# --- history prefixes -----------------------------------------------------


@pytest.mark.spec("CSB-17-005")
@pytest.mark.spec("CSB-17-010")
def test_empty_prefix_is_valid() -> None:
    assert is_valid_cs_history_prefix([])


@pytest.mark.spec("CSB-17-005")
def test_every_prefix_of_every_valid_history_is_valid() -> None:
    for history in valid_cs_histories():
        for length in range(len(history) + 1):
            assert is_valid_cs_history_prefix(history[:length])


@pytest.mark.spec("CSB-17-005")
def test_accepted_prefixes_are_exactly_the_prefixes_of_valid_histories() -> (
    None
):
    """The converse of the test above — the half that gives the API meaning.

    One direction alone would also be satisfied by a predicate that accepts
    everything. This pins the accepted set to *exactly* the prefix-closure of
    the 70 valid histories, so every accepted prefix is a trajectory some real
    case could actually be on, and no legal in-progress case is rejected.
    """
    closure = {
        history[:length]
        for history in valid_cs_histories()
        for length in range(len(history) + 1)
    }

    accepted = {
        candidate
        for length in range(len(CS_EVENTS) + 1)
        for candidate in permutations(CS_EVENTS, length)
        if is_valid_cs_history_prefix(list(candidate))
    }

    assert accepted == closure


@pytest.mark.spec("CSB-17-005")
@pytest.mark.spec("CSB-17-011")
def test_every_accepted_prefix_extends_to_a_complete_valid_history() -> None:
    """No accepted prefix is a dead end.

    Stated the way a caller cares about it: a case sitting on any prefix the
    predicate accepts always has some legal route left to `VFDPXA`. Note that
    the accepted set is derived from the predicate, not from
    `valid_cs_histories()`, so this is not a restatement of the closure test.
    """
    completions = valid_cs_histories()

    for length in range(len(CS_EVENTS) + 1):
        for candidate in permutations(CS_EVENTS, length):
            if not is_valid_cs_history_prefix(list(candidate)):
                continue
            assert any(
                history[:length] == candidate for history in completions
            ), f"accepted prefix {_as_string(candidate)} has no completion"


@pytest.mark.spec("CSB-17-005")
@pytest.mark.spec("CSB-17-010")
@pytest.mark.parametrize(
    "prefix",
    [
        [CSEvent.V],
        [CSEvent.V, CSEvent.F],
        [CSEvent.X],  # ends in ephemeral pX — nothing has come next yet
        [CSEvent.P],  # ends in ephemeral vP
        [CSEvent.A, CSEvent.V],
    ],
)
@pytest.mark.spec("CSB-17-015")
def test_accepted_prefixes(prefix: list[CSEvent]) -> None:
    assert is_valid_cs_history_prefix(prefix)


@pytest.mark.spec("CSB-17-005")
@pytest.mark.parametrize(
    "prefix",
    [
        [CSEvent.F],  # F before V
        [CSEvent.D],  # D before F
        [CSEvent.X, CSEvent.A],  # pX requires P next
        [CSEvent.P, CSEvent.A],  # vP requires V next
        [CSEvent.V, CSEvent.V],  # repeated event
    ],
)
def test_rejected_prefixes(prefix: list[CSEvent]) -> None:
    assert not is_valid_cs_history_prefix(prefix)


@pytest.mark.spec("CSB-17-005")
def test_prefix_can_start_from_a_non_initial_state() -> None:
    assert is_valid_cs_history_prefix([CSEvent.F], start=CS.Vfdpxa)
    assert not is_valid_cs_history_prefix([CSEvent.V], start=CS.Vfdpxa)


@pytest.mark.spec("CSB-17-004")
def test_replay_from_a_non_initial_state() -> None:
    assert replay_cs_history([CSEvent.F], start=CS.Vfdpxa) is CS.VFdpxa


def test_replay_rejects_repeated_events() -> None:
    with pytest.raises(VultronValidationError, match="more than once"):
        replay_cs_history([CSEvent.V, CSEvent.P, CSEvent.V])


def test_replay_of_empty_sequence_returns_the_start_state() -> None:
    assert replay_cs_history([]) is CS.vfdpxa
    assert replay_cs_history([], start=CS.VFdPxa) is CS.VFdPxa


# --- input coercion -------------------------------------------------------
#
# `CSEvent` is a StrEnum, and the legacy `case_states.validations` API this
# module replaces took plain strings ("VFDPXA"), so a migrating caller will
# naturally pass them. These pin that the string form works and that garbage
# makes the predicates answer False rather than raise.


@pytest.mark.spec("CSB-17-004")
@pytest.mark.parametrize(
    ("history", "expected"),
    [
        ("VFDPXA", True),
        ("FVDPXA", False),  # F before V
        ("VDFPXA", False),  # D before F
        ("VFDXPA", True),  # X then P — pX satisfied by the adjacent P
        ("PVFDXA", True),  # P then V — vP satisfied by the adjacent V
    ],
)
def test_string_histories_match_the_enum_form(
    history: str, expected: bool
) -> None:
    assert is_valid_cs_history(history) is expected
    assert is_valid_cs_history([CSEvent(c) for c in history]) is expected


@pytest.mark.spec("CSB-17-005")
def test_string_prefixes_are_accepted() -> None:
    assert is_valid_cs_history_prefix("VF")
    assert is_valid_cs_history_prefix(["V", "F"])
    assert not is_valid_cs_history_prefix("F")


def test_apply_cs_event_accepts_the_string_form() -> None:
    assert apply_cs_event(CS.vfdpxa, "V") is CS.Vfdpxa


@pytest.mark.parametrize(
    "events",
    [
        ["Z"],  # not a CS event letter
        ["v"],  # lowercase is a state letter, not an event
        [None],
        [1],
        [["V"]],  # unhashable
    ],
)
def test_predicates_reject_non_events_without_raising(events: list) -> None:
    """A predicate must answer, not explode, on bad input."""
    assert is_valid_cs_history_prefix(events) is False
    assert is_valid_cs_history(events) is False


def test_ensure_valid_cs_history_names_the_offending_value() -> None:
    with pytest.raises(VultronValidationError, match="is not a CS event"):
        ensure_valid_cs_history(["Z", "F", "D", "P", "X", "A"])


def test_replay_rejects_non_events() -> None:
    with pytest.raises(VultronValidationError, match="is not a CS event"):
        replay_cs_history(["V", "Z"])
