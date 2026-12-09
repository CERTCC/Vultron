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


"""Case advice for one vendor, and the generated rules over it (ADR-0216,
SHD-05-007)."""

from fractions import Fraction

import pytest
from pydantic import ValidationError

from test.measure.action_rules.builders import ACTION_RULES_GROUP
from test.measure.history.builders import (
    OWNER,
    VENDOR as VENDOR_1,
    Ledger,
    participant,
    seat_unnotified_vendor,
    status,
)
from vultron.core.states.cs import CS
from vultron.core.states.cs_invariants import (
    CSEvent,
    cs_happened_events,
    required_next_cs_events,
)
from vultron.core.states.em import EM, EM_TRIGGER_ROLES, EM_Trigger
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import (
    ANY_ROLE,
    VENDOR,
    ConditionalBranch,
    ConditionalVerdict,
    GeneratedRule,
    Machine,
    MatchStatus,
    OptionVerdict,
    PositionKey,
    RulePattern,
    VendorScore,
    case_advice_desiderata,
    case_points,
    conditional_verdicts,
    conditionals_from,
    generated_rules,
    group_positions,
    machine_of,
    point_at,
    point_prefix,
    rules_from,
    trigger_of,
    vendor_points,
)
from vultron.measure.action_rules.verdicts import VendorPoint
from vultron.measure.advice import (
    Band,
    Part,
    advise,
    open_options,
    option_shifts,
)
from vultron.measure.standing import StandingGap, StandingRecord, case_standing
from vultron.measure.standing.joint import joint_step

pytestmark = ACTION_RULES_GROUP


def _key(point: VendorPoint) -> tuple[RM, CS, EM]:
    p = point.position
    return (p.rm, p.cs, p.em)


def _bands_at(
    rule_option: str,
) -> dict[tuple[RM, CS, EM], set[tuple[Band, bool]]]:
    """Each position's bands for *rule_option*, over every point there."""
    found: dict[tuple[RM, CS, EM], set[tuple[Band, bool]]] = {}
    for point in vendor_points():
        for v in point.verdicts:
            if v.option.name == rule_option and v.score is not None:
                found.setdefault(_key(point), set()).add(
                    (v.score.band, v.forced)
                )
    return found


def test_each_position_and_open_set_of_one_vendor_is_read_once() -> None:
    keys = [(*_key(p), p.open_desiderata) for p in vendor_points()]
    assert len(keys) == len(set(keys))
    assert keys[0][:3] == (RM.START, CS.vfdpxa, EM.NONE)
    assert keys[0][3] == tuple(case_advice_desiderata())
    assert all(p.position.consent is None for p in vendor_points())
    positions = {_key(p) for p in vendor_points()}
    assert (RM.DEFERRED, CS.Vfdpxa, EM.NONE) in positions


def test_a_desideratum_is_open_until_either_of_its_events_happens() -> None:
    deferred = [
        p.open_desiderata
        for p in vendor_points()
        if _key(p) == (RM.DEFERRED, CS.Vfdpxa, EM.NONE)
        and p.open_desiderata is not None
    ]
    assert len(deferred) == 2
    accepted, never = sorted(deferred, key=len)
    assert "Ac_i≺P" in never
    assert "Ac_i≺P" not in accepted
    assert set(accepted) < set(never)


_COMPLETION = "F_i, P, Ex≺C_i"


def test_a_six_event_desideratum_is_closed_once_either_event_happens() -> None:
    """``D ≺ P`` and ``V ≺ P`` read the walk's own events, as the one-vendor
    desiderata do: closed once the public is aware."""
    public = [
        p.open_desiderata
        for p in vendor_points()
        if CSEvent.P in cs_happened_events(p.position.cs)
    ]
    assert public
    for opened in public:
        assert opened is not None
        assert {"D≺P", "V≺P", "F≺P", "P≺X", "P≺A"}.isdisjoint(opened)
    (start,) = [
        p.open_desiderata
        for p in vendor_points()
        if _key(p) == (RM.START, CS.vfdpxa, EM.NONE)
    ]
    assert start is not None
    assert {"D≺P", "V≺P", "X≺A"} <= set(start)
    done = {
        p.open_desiderata
        for p in vendor_points()
        if p.position.cs is CS.VFDPXA
    }
    # The completion goal also orders the embargo exit, which may never
    # occur, so it stays open until the embargo exits or the walk ends.
    assert None not in done
    assert {tuple(n for n in o or () if n != _COMPLETION) for o in done} == {
        ()
    }, "every desideratum of the six events is settled once all six happen"


def test_the_completion_goal_stays_open_after_the_close() -> None:
    """A scoped ordering (ADR-0229): once the vendor has closed, a later
    completion event can still break the goal, so it stays open until
    every completion event has occurred."""
    closed = [
        p.open_desiderata
        for p in vendor_points()
        if p.position.rm is RM.CLOSED
        and p.position.cs is CS.Vfdpxa
        and p.position.em is not EM.EXITED
    ]
    assert closed
    assert all(o is not None and _COMPLETION in o for o in closed)


@pytest.mark.spec("SHD-05-007")
def test_each_verdict_is_the_band_of_a_case_whose_only_scope_is_the_vendor() -> (
    None
):
    checked = 0
    for point in vendor_points():
        prefix = point_prefix(point)
        advice = advise(
            option_shifts(prefix, open_options(prefix)), lambda _: False
        )
        for verdict in point.verdicts:
            if verdict.score is None:
                continue
            step = joint_step(prefix, {VENDOR: 1}, verdict.option)
            assert advice[step].band is verdict.score.band, (point, verdict)
            checked += 1
    assert checked > len(vendor_points())


def test_one_vendors_band_is_never_a_trade_off() -> None:
    bands = {
        v.score.band
        for p in vendor_points()
        for v in p.verdicts
        if v.score is not None
    }
    assert bands == {Band.HARM_FREE, Band.UNHELPFUL}


def test_a_score_whose_band_its_deciding_part_does_not_give_is_refused() -> (
    None
):
    with pytest.raises(ValidationError, match="harm-free band"):
        VendorScore(
            band=Band.UNHELPFUL,
            deciding_part=Part.END,
            deciding_size=Fraction(1, 2),
            changes={},
        )


def test_a_live_vendor_not_yet_notified_stands_at_vfd_beside_the_case() -> (
    None
):
    ledger = Ledger()
    ledger.genesis(
        [
            participant(
                OWNER,
                [status("owner-r", OWNER, "RECEIVED")],
                roles=("CASE_OWNER",),
            )
        ],
        with_embargo=False,
    )
    seat_unnotified_vendor(ledger, VENDOR_1)
    (point,) = case_points(case_standing(ledger.case_ledger()))
    assert point.position.cs is CS.vfdpxa
    assert point.position.rm is RM.START
    assert point.position.consent is None
    (aware,) = [
        v for v in point.verdicts if v.option.name == "cs.vendor_becomes_aware"
    ]
    (receipt,) = [v for v in point.verdicts if v.option.name == "rm.receive"]
    assert aware.score is not None
    assert aware.score == receipt.score
    assert aware.option.participant == VENDOR_1


def test_a_record_with_a_gap_has_no_points() -> None:
    record = StandingRecord(
        case_id="c",
        end_confirmed=False,
        gap=StandingGap(missing_log_indices=[1]),
    )
    assert case_points(record) == ()


def test_a_verdict_holds_a_band_or_why_not() -> None:
    verdict = point_at(RM.START, CS.vfdpxa, EM.NONE).verdicts[0]
    with pytest.raises(ValidationError, match="a band or the reason"):
        OptionVerdict(option=verdict.option, roles=verdict.roles)


# --- SHD-05-015 to SHD-05-017: the generated rules ---


@pytest.mark.spec("SHD-05-015")
def test_each_generated_rules_patterns_hold_exactly_its_bands_positions() -> (
    None
):
    rules = generated_rules()
    assert rules
    for rule in rules:
        expected = {
            key
            for key, bands in _bands_at(rule.option).items()
            if bands == {(rule.band, rule.forced)}
        }
        covered = {
            _key(p)
            for p in vendor_points()
            if any(
                pattern.match(p.position).status is MatchStatus.MATCHED
                for pattern in rule.patterns
            )
        }
        assert covered == expected, rule.option
        assert all(not pattern.reads_consent for pattern in rule.patterns)


@pytest.mark.spec("SHD-05-015")
def test_one_generated_rule_for_each_scored_option_band_and_forced_mark() -> (
    None
):
    options = {
        v.option.name
        for p in vendor_points()
        for v in p.verdicts
        if v.score is not None
    }
    expected = {
        (option, *only)
        for option in options
        for bands in _bands_at(option).values()
        if len(bands) == 1
        for only in bands
    }
    found = [(r.option, r.band, r.forced) for r in generated_rules()]
    assert len(found) == len(set(found))
    assert set(found) == expected


@pytest.mark.spec("SHD-05-029")
def test_a_position_whose_band_depends_on_its_history_is_conditional() -> None:
    conditional = conditional_verdicts()
    assert conditional
    for verdict in conditional:
        key = (verdict.position.rm, verdict.position.cs, verdict.position.em)
        assert {b.band for b in verdict.branches} == {
            band for band, _ in _bands_at(verdict.option)[key]
        }
        opens = [frozenset(b.open) for b in verdict.branches]
        assert len(set(opens)) == len(opens)
    covered = {(v.option, v.position) for v in conditional}
    for option in {v.option for v in conditional}:
        for key, bands in _bands_at(option).items():
            in_table = (option, PositionKey(*key)) in covered
            assert in_table == (len({b for b, _ in bands}) > 1)


@pytest.mark.spec("SHD-05-029")
def test_accepting_a_deferred_report_is_good_only_if_it_was_never_accepted() -> (
    None
):
    (verdict,) = [
        v
        for v in conditional_verdicts()
        if v.option == "rm.accept"
        and v.position == PositionKey(RM.DEFERRED, CS.Vfdpxa, EM.NONE)
    ]
    by_band = {b.band: b for b in verdict.branches}
    assert "Ac_i≺P" in by_band[Band.HARM_FREE].open
    assert "Ac_i≺P" in by_band[Band.UNHELPFUL].settled
    assert "harm-free while" in verdict.caveat
    assert "unhelpful once" in verdict.caveat


@pytest.mark.spec("SHD-05-030")
def test_a_verdict_on_a_forced_event_is_marked_forced() -> None:
    for point in vendor_points():
        required = required_next_cs_events(point.position.cs)
        for v in point.verdicts:
            event = getattr(v.option, "event", None)
            assert v.forced == (event is not None and event in required)
    forced = {(r.option, r.band) for r in generated_rules() if r.forced}
    assert ("cs.public_becomes_aware", Band.UNHELPFUL) in forced


@pytest.mark.spec("SHD-05-016")
def test_each_generated_rule_carries_the_role_case_advice_gives_its_option() -> (
    None
):
    for rule in generated_rules():
        machine = machine_of(rule.option)
        if machine is Machine.EM:
            role = EM_TRIGGER_ROLES[EM_Trigger(trigger_of(rule.option))]
            assert rule.role == (role or ANY_ROLE)
        else:
            assert rule.role is CVDRole.VENDOR


@pytest.mark.spec("SHD-05-017")
def test_no_generated_rule_names_an_option_case_advice_does_not_band() -> None:
    banded = {
        v.option.name
        for p in vendor_points()
        for v in p.verdicts
        if v.score is not None
    }
    for rule in generated_rules():
        assert rule.option in banded
        assert machine_of(rule.option) is not Machine.PEC
    names = {r.option for r in generated_rules()}
    assert "cs.exploit_made_public" not in names
    assert "cs.attacks_are_observed" not in names


def test_generated_rules_are_the_same_on_every_build() -> None:
    assert rules_from(vendor_points()) == generated_rules()


def test_grouping_covers_the_targets_and_none_of_the_others() -> None:
    targets = [
        PositionKey(RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE),
        PositionKey(RM.ACCEPTED, CS.VFdPxa, EM.NONE),
    ]
    others = [
        PositionKey(RM.ACCEPTED, CS.Vfdpxa, EM.ACTIVE),
        PositionKey(RM.DEFERRED, CS.VFdpxa, EM.ACTIVE),
    ]
    patterns = group_positions(targets, others)
    assert patterns
    for key in targets:
        assert any(_covers(p, key) for p in patterns)
    for key in others:
        assert not any(_covers(p, key) for p in patterns)


def test_a_part_that_does_not_reach_every_state_names_only_covered_ones() -> (
    None
):
    targets = [PositionKey(RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE)]
    others = [PositionKey(RM.DEFERRED, CS.VFdpxa, EM.ACTIVE)]
    (pattern,) = group_positions(targets, others)
    assert pattern.rm == {RM.ACCEPTED}
    assert pattern.em is None
    assert pattern.cs == "......"


def test_a_position_both_target_and_other_is_refused() -> None:
    key = PositionKey(RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE)
    with pytest.raises(ValueError, match="both targets and others"):
        group_positions([key], [key])


def _covers(pattern: RulePattern, key: PositionKey) -> bool:
    return (
        pattern.matches_cs(key.cs)
        and (pattern.rm is None or key.rm in pattern.rm)
        and (pattern.em is None or key.em in pattern.em)
    )


@pytest.mark.spec("SHD-05-005")
def test_each_authored_option_is_an_option_case_advice_can_list() -> None:
    from vultron.measure.action_rules import authored_rules

    listed = {v.option.name for p in vendor_points() for v in p.verdicts}
    for rule in authored_rules():
        option = rule.option
        if option is None:
            continue
        if machine_of(option) is Machine.PEC:
            # Case advice has no PEC options yet (#6677): named by its trigger.
            continue
        assert option in listed, rule


# --- the generated tables refuse what they cannot state ---


def test_a_generated_rule_with_no_pattern_is_refused() -> None:
    with pytest.raises(ValidationError, match="patterns"):
        GeneratedRule(
            option="cs.fix_is_ready",
            role=CVDRole.VENDOR,
            band=Band.HARM_FREE,
            patterns=(),
        )


def test_a_conditional_branch_that_names_no_desideratum_is_refused() -> None:
    with pytest.raises(ValidationError, match="names the desiderata"):
        ConditionalBranch(band=Band.HARM_FREE)


_DEFERRED = PositionKey(RM.DEFERRED, CS.Vfdpxa, EM.NONE)
_GOOD = ConditionalBranch(band=Band.HARM_FREE, open=("Ac_i≺P",))
_BAD = ConditionalBranch(band=Band.UNHELPFUL, settled=("Ac_i≺P",))


@pytest.mark.parametrize(
    ("branches", "message"),
    [((_GOOD,), "at least 2"), ((_GOOD, _GOOD), "has its band")],
    ids=["one-branch", "repeated-band"],
)
def test_a_conditional_verdict_needs_two_distinct_bands(
    branches: tuple[ConditionalBranch, ConditionalBranch]
    | tuple[ConditionalBranch],
    message: str,
) -> None:
    with pytest.raises(ValidationError, match=message):
        ConditionalVerdict(
            option="rm.accept",
            role=CVDRole.VENDOR,
            position=_DEFERRED,
            branches=branches,
        )


def test_an_option_forced_on_one_history_and_not_another_is_refused() -> None:
    point = point_at(RM.START, CS.vfdpxa, EM.NONE)
    first = point.model_copy(update={"open_desiderata": ("D≺P",)})
    flipped = tuple(
        v.model_copy(update={"forced": not v.forced}) for v in point.verdicts
    )
    second = point.model_copy(
        update={"open_desiderata": ("V≺P",), "verdicts": flipped}
    )
    for build in (rules_from, conditionals_from):
        with pytest.raises(
            ValueError, match=r"forced at .* on some histories"
        ):
            build([first, second])


def test_a_point_no_walk_reaches_is_refused() -> None:
    with pytest.raises(KeyError, match="no walk reaches"):
        point_at(RM.START, CS.VFDPXA, EM.NONE)
    with pytest.raises(KeyError, match="no walk reaches"):
        point_at(RM.START, CS.vfdpxa, EM.NONE, opened=("not-a-set",))


def test_a_live_points_walk_or_an_unknown_one_is_refused() -> None:
    point = point_at(RM.START, CS.vfdpxa, EM.NONE)
    with pytest.raises(KeyError, match="no walk of its own"):
        point_prefix(point.model_copy(update={"open_desiderata": None}))
    with pytest.raises(KeyError):
        point_prefix(point.model_copy(update={"open_desiderata": ("x",)}))


@pytest.mark.spec("CEH-10-004")
def test_a_desideratum_whose_earlier_event_came_is_no_longer_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``a ≺ b`` is met once ``a`` has occurred, so no option changes it;
    a group on the left stays open until a member or ``b`` occurs
    (ADR-0227)."""
    from vultron.measure.action_rules import verdicts
    from vultron.measure.baselines import (
        ONE_VENDOR_MODEL,
        Event,
        EventKind,
        FirstOf,
        WalkPrefix,
        ordering,
    )

    fix, deployed, public = (
        Event(EventKind.F, 1),
        Event(EventKind.D, 1),
        Event(EventKind.P),
    )
    template = next(iter(case_advice_desiderata().values()))
    listed = {
        "F≺P": template._replace(query=ordering(fix, public)),
        "(F∨D)≺P": template._replace(
            query=ordering(FirstOf(frozenset({fix, deployed})), public)
        ),
    }
    monkeypatch.setattr(verdicts, "case_advice_desiderata", lambda: listed)

    def open_after(*steps: frozenset[Event]) -> tuple[str, ...]:
        return verdicts.open_desiderata(
            WalkPrefix(ONE_VENDOR_MODEL.initial, steps)
        )

    assert open_after() == ("F≺P", "(F∨D)≺P")
    assert open_after(frozenset({fix})) == ()
    assert open_after(frozenset({deployed})) == ("F≺P",)
    assert open_after(frozenset({public})) == ()
