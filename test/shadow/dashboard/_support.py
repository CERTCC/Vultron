"""What the case shadow tool's dashboard tests share: the committed
recordings they read and the readings and analyses of them, the vendor
they name, the headless page run's timeout and text reader, and the case
whose only proposal is rejected.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from test.measure.history.builders import (
    CM,
    EMBARGO_2,
    OWNER,
    REPORTER,
    VENDOR as LEDGER_VENDOR,
    Ledger,
    embargo,
    participant,
    seat_vendor,
    status,
)
from vultron.core.models.case_reading import CaseReading, UnobservableFact
from vultron.core.states.cs_invariants import CSEvent
from vultron.demo.recordings.layout import RECORDINGS_DIR
from vultron.shadow.analysis import CaseAnalysis, analyse
from vultron.shadow.readers import VultronCaseReader

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from streamlit.testing.v1.element_tree import Element

#: Seconds one script run may take; the first run imports the measures.
TIMEOUT = 60

#: The rv recording of the case actor's ledger.
RV = RECORDINGS_DIR / "rv" / "case-actor.jsonl"

#: The rcvv-embargo recording of the case actor's ledger.
RCVV = RECORDINGS_DIR / "rcvv-embargo" / "case-actor.jsonl"

VENDOR = "https://vendor.example/actors/vendor"


def texts(elements: Iterable[Element]) -> list[str]:
    """Each page element's value, as text."""
    return [str(element.value) for element in elements]


def read_recording(path: Path = RCVV) -> CaseReading:
    """The Vultron case reader's reading of the recording at *path*."""
    return VultronCaseReader(root=RECORDINGS_DIR).read_case(str(path))


def recording_analysis(path: Path = RCVV) -> CaseAnalysis:
    """The analysis of the recording at *path*."""
    return analyse(read_recording(path))


def reading_with_d_unobservable() -> CaseReading:
    """The rcvv-embargo reading, from a source that cannot observe a fix
    being deployed (D)."""
    recorded = read_recording(RCVV)
    return CaseReading(
        ledger=recorded.ledger,
        citations=recorded.citations,
        unobservable=(
            UnobservableFact(
                fact="Fix Deployed (D)",
                why="no field",
                events=frozenset({CSEvent.D}),
            ),
        ),
    )


def rejected_only_proposal(rejected: bool = True) -> tuple[Ledger, int]:
    """A case with no embargo, a vendor whose fix is not ready, a reporter's
    first proposal, and, when *rejected*, the Case Owner's rejection of it;
    the proposal's log index."""
    ledger = Ledger()
    ledger.genesis(
        [
            participant(
                CM, [status("cm-r", CM, "RECEIVED")], roles=("CASE_MANAGER",)
            ),
            participant(
                OWNER,
                [status("owner-r", OWNER, "RECEIVED")],
                roles=("CASE_OWNER",),
            ),
            participant(
                REPORTER,
                [status("reporter-a", REPORTER, "ACCEPTED")],
                roles=("REPORTER",),
            ),
        ],
        with_embargo=False,
    )
    seat_vendor(ledger, LEDGER_VENDOR, "Vf")
    proposed = ledger.add(
        "invite_to_embargo_on_case",
        "Invite",
        REPORTER,
        embargo(EMBARGO_2, "2026-03-01T00:00:00+00:00"),
    )
    if not rejected:
        return ledger, proposed
    ledger.add(
        "reject_embargo_proposal_on_case",
        "Update",
        OWNER,
        {**embargo(EMBARGO_2), "status": "REJECTED"},
    )
    return ledger, proposed
