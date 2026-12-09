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
"""A profile is data: a second one needs no code, and a malformed one is
refused at construction (CEH-10-002, ADR-0239)."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from test.measure.profiles._cases import (
    VENDOR,
    at,
    aware,
    fix,
    history,
    public,
)
from vultron.measure.profiles import (
    CRA,
    LimitCheck,
    Profile,
    UnrecordedEvent,
    Verdict,
    evaluate_profile,
)

#: A second, test-only profile, as a file would hold it: nothing but JSON.
_SECOND = json.dumps(
    {
        "key": "second",
        "title": "A second, test-only profile",
        "source": "A coordinator's published policy",
        "entries": [
            {
                "key": "coordinator-informs-vendor",
                "summary": "The coordinator's vendor is aware within a day.",
                "role": "vendor",
                "strength": "duty",
                "citation": "Section 1",
                "check": {
                    "type": "limit",
                    "start": "Va",
                    "end": "F",
                    "at_most": "P1D",
                },
            },
            {
                "key": "aware-before-public",
                "summary": "The vendor is aware before the public.",
                "role": "vendor",
                "strength": "expectation",
                "citation": "Section 2",
                "check": {
                    "type": "ordering",
                    "desideratum": r"$\evV \prec \evP$",
                },
            },
            {
                "key": "advisory",
                "summary": "The vendor publishes an advisory.",
                "role": "vendor",
                "strength": "duty",
                "citation": "Section 3",
                "unrecorded": [{"name": "an advisory"}],
            },
        ],
    }
)


def _entry(**fields: object) -> dict[str, object]:
    return {
        "key": "entry",
        "summary": "An entry.",
        "role": "vendor",
        "strength": "duty",
        "citation": "Somewhere",
        **fields,
    }


def _limit(**fields: object) -> dict[str, object]:
    return {"type": "limit", "start": "V", "end": "F", **fields}


@pytest.mark.spec("CEH-10-002")
def test_a_second_profile_is_read_from_data_with_no_code_change(
    tmp_path: Path,
) -> None:
    """A profile written to a file and read back judges a case through the
    same code the CRA profile uses."""
    file = tmp_path / "second.json"
    file.write_text(_SECOND, encoding="utf-8")
    second = Profile.model_validate_json(file.read_text(encoding="utf-8"))
    events = history(aware(1), fix(4), public(9))
    reading = evaluate_profile(second, events, VENDOR, as_of=at(50))
    assert [(v.key, v.verdict) for v in reading.verdicts] == [
        ("coordinator-informs-vendor", Verdict.OPEN),
        ("aware-before-public", Verdict.MET),
        ("advisory", None),
    ]
    assert reading.verdict("advisory").needs == (
        UnrecordedEvent(name="an advisory"),
    )
    assert second.key != CRA.key


@pytest.mark.spec("CEH-10-002")
def test_a_profile_round_trips_through_json() -> None:
    """A profile written as JSON reads back equal, its limits as ISO 8601
    durations in canonical form (DUR-05-002, DUR-03-001)."""
    written = CRA.model_dump_json()
    early = json.loads(written)["entries"][5]
    assert (early["key"], early["check"]["at_most"]) == (
        "early-warning",
        "P1D",
    )
    assert Profile.model_validate_json(written) == CRA


@pytest.mark.parametrize(
    ("check", "match"),
    [
        pytest.param(_limit(), "lower bound, an upper bound", id="no-bound"),
        pytest.param(
            _limit(at_least="P2D", at_most="P1D"),
            "above the upper bound",
            id="crossed",
        ),
        pytest.param(
            _limit(end="V", at_most="P1D"), "two different", id="one-event"
        ),
        pytest.param(
            _limit(start="Ex", end="ExOwn", at_most="P1D"),
            "two different kinds of recorded event",
            id="two-exit-causes",
        ),
        pytest.param(
            _limit(start="Ep", at_most="P1D"),
            "records no event of kind",
            id="unrecorded-kind",
        ),
        pytest.param(_limit(at_most="P1W"), "DUR-02-002", id="week-unit"),
        pytest.param(_limit(at_most=86400), "DUR-01-002", id="a-number"),
        pytest.param(
            {"type": "ordering", "desideratum": "no such thing"},
            "no desideratum prints",
            id="unknown-desideratum",
        ),
    ],
)
def test_a_malformed_check_is_refused(
    check: dict[str, object], match: str
) -> None:
    with pytest.raises(ValidationError, match=match):
        Profile.model_validate(
            {
                "key": "p",
                "title": "P",
                "source": "S",
                "entries": [_entry(check=check)],
            }
        )


def test_an_entry_with_no_check_must_name_what_it_needs() -> None:
    with pytest.raises(ValidationError, match="must name the events"):
        Profile.model_validate(
            {"key": "p", "title": "P", "source": "S", "entries": [_entry()]}
        )


def test_a_profile_refuses_two_entries_with_one_key() -> None:
    entry = _entry(unrecorded=[{"name": "a thing"}])
    with pytest.raises(ValidationError, match="appear twice: entry"):
        Profile.model_validate(
            {
                "key": "p",
                "title": "P",
                "source": "S",
                "entries": [entry, entry],
            }
        )


def test_a_profile_needs_an_entry() -> None:
    with pytest.raises(ValidationError):
        Profile.model_validate(
            {"key": "p", "title": "P", "source": "S", "entries": []}
        )


def test_a_condition_must_be_a_recorded_kind() -> None:
    with pytest.raises(ValidationError, match="records no event of kind"):
        Profile.model_validate(
            {
                "key": "p",
                "title": "P",
                "source": "S",
                "entries": [
                    _entry(conditions=["Rp"], unrecorded=[{"name": "x"}])
                ],
            }
        )


def test_a_bound_exactly_at_the_limit_meets_it() -> None:
    limit = LimitCheck.model_validate(_limit(at_least="PT1H", at_most="PT2H"))
    assert limit.within(timedelta(hours=1))
    assert limit.within(timedelta(hours=2))
    assert not limit.within(timedelta(hours=2, microseconds=1))
    assert not limit.within(timedelta(minutes=59))


def test_needs_lists_the_unrecorded_ends_then_the_rest_once_each() -> None:
    """An event named as an end and again in ``unrecorded`` is needed once."""
    report = {"name": "a report"}
    profile = Profile.model_validate(
        {
            "key": "p",
            "title": "P",
            "source": "S",
            "entries": [
                _entry(
                    check=_limit(end=report, at_most="P1D"),
                    unrecorded=[{"name": "a warning"}, report],
                )
            ],
        }
    )
    assert profile.entry("entry").needs == (
        UnrecordedEvent(name="a report"),
        UnrecordedEvent(name="a warning"),
    )
    with pytest.raises(KeyError, match="has no entry"):
        profile.entry("missing")
