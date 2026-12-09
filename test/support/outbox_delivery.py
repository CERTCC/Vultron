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

"""Drain one outbox item through the real HTTP delivery adapter.

The request is caught at ``AsyncClient.send``, so the URL each POST goes to
is the one the delivery adapter chose from the sealed body (OX-07-001).
"""

import asyncio
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from vultron.adapters.driven.http_delivery import HttpDeliveryAdapter
from vultron.adapters.driving.fastapi import outbox_handler as oh
from vultron.core.ports.datalayer import DataLayer


def posts_of_outbox_item(
    actor_id: str, activity_id: str, dl: DataLayer
) -> list[tuple[str, dict[str, Any]]]:
    """Deliver *activity_id* from *actor_id*'s outbox in *dl*, with no retry,
    every POST answered 202; return each POST's URL and parsed body."""
    adapter = HttpDeliveryAdapter(max_retries=0, initial_delay=0.0)
    with patch("httpx2.AsyncClient.send", new_callable=AsyncMock) as send:
        send.return_value = MagicMock(status_code=202)
        asyncio.run(oh.handle_outbox_item(actor_id, activity_id, dl, adapter))
    requests = [call.args[0] for call in send.call_args_list]
    return [(str(r.url), json.loads(r.content)) for r in requests]


def assert_posted_once_to_inbox_of(
    recipient: str, actor_id: str, activity_id: str, dl: DataLayer
) -> dict[str, Any]:
    """Require one POST of *activity_id*, to *recipient*'s inbox alone, when
    *actor_id*'s outbox delivers it; return the body posted."""
    posts = posts_of_outbox_item(actor_id, activity_id, dl)
    assert [url for url, _ in posts] == [f"{recipient}/inbox/"]
    body = posts[0][1]
    assert body["id"] == activity_id
    return body


__all__ = ["assert_posted_once_to_inbox_of", "posts_of_outbox_item"]
