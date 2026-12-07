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
"""An Invite's ``end_time`` sets its expiry, not the receiver's window (CM-28-002).

The receiver measures an ``Invite(EmbargoEvent)``'s deadline as it extracts
the Invite, with its configured policy window
(``ActorConfig.default_rsvp_window``, CM-18-023) passed to extraction.  When
the Invite carries an ``end_time``, that value is the deadline whether it
falls before or after the window would.  ``test_extractor.py`` carries
CM-28-002's other two halves: the window applies when the Invite names no
deadline, and an ``end_time`` past the embargo's own end is clamped down to
it (EP-07-006, EP-07-011).
"""

from datetime import UTC, datetime, timedelta

import pytest

from test.support.objects import make
from test.support.received import extract_stamped
from vultron.core.models.events.embargo import (
    InviteToEmbargoOnCaseReceivedEvent,
)
from vultron.wire.as2.factories import em_propose_embargo_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_CASE = "https://example.org/cases/cm28-002"
_MANAGER = "https://example.org/case-actors/cm28-002"
_INVITEE = "https://example.org/vendors/cm28-002"

#: The receiver's local policy window, set away from the 7-day default so a
#: deadline that came from it cannot pass for one that came from the wire.
_LOCAL_WINDOW = timedelta(days=10)

_PUBLISHED = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
_EMBARGO_END = _PUBLISHED + timedelta(days=45)


def _embargo() -> as_EmbargoEvent:
    return make(as_EmbargoEvent, context=_CASE, end_time=_EMBARGO_END)


def _received_deadline(invite: as_Invite) -> datetime:
    """The deadline the receiver extracts, under its own policy window."""
    event = extract_stamped(invite, default_rsvp_window=_LOCAL_WINDOW)
    assert isinstance(event, InviteToEmbargoOnCaseReceivedEvent)
    return event.rsvp_deadline


@pytest.mark.spec("CM-28-002")
@pytest.mark.parametrize(
    "offset",
    [
        pytest.param(timedelta(days=5), id="before-the-local-window"),
        pytest.param(timedelta(days=20), id="after-the-local-window"),
    ],
)
def test_the_invites_end_time_is_the_deadline_over_the_local_window(
    offset: timedelta,
) -> None:
    """The sender's ``end_time`` wins, earlier or later than the window."""
    end_time = _PUBLISHED + offset
    invite = em_propose_embargo_activity(
        _embargo(),
        context=_CASE,
        rsvp_deadline=end_time,
        at=_PUBLISHED,
        actor=_MANAGER,
        to=[_INVITEE],
    )
    assert invite.end_time == end_time
    assert invite.published == _PUBLISHED

    deadline = _received_deadline(invite)

    assert deadline == end_time
    assert deadline != _PUBLISHED + _LOCAL_WINDOW
