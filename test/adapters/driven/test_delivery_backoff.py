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
"""Tests for SYNC-5: HttpDeliveryAdapter retry/backoff behaviour.

Spec: SYNC-05-001, SYNC-05-002.
"""

import asyncio
import json
from typing import Never
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2 as httpx
import pytest

from vultron.adapters.driven.http_delivery import (
    DEFAULT_BACKOFF_MULTIPLIER,
    DEFAULT_DELIVERY_TIMEOUT,
    DEFAULT_INITIAL_DELAY,
    DEFAULT_MAX_DELAY,
    DEFAULT_MAX_RETRIES,
    DeliveryError,
    HttpDeliveryAdapter,
)

RECIPIENT_URI = "https://example.org/actors/alice"
ACTIVITY_ID = "https://example.org/activities/act1"

#: The sealed body the outbox handler hands the adapter (VM-08-003).  The
#: adapter POSTs it as-is, so its content is immaterial to these tests.
BODY = json.dumps(
    {
        "id": ACTIVITY_ID,
        "type": "Announce",
        "actor": "https://example.org/actors/case-actor",
        "object": {"id": "https://example.org/objects/obj1", "type": "Note"},
    }
)


class TestDefaultConstants:
    """Default constants are documented per SYNC-05-002."""

    def test_default_max_retries(self) -> None:
        assert DEFAULT_MAX_RETRIES == 3

    def test_default_initial_delay(self) -> None:
        assert DEFAULT_INITIAL_DELAY == 0.5

    def test_default_backoff_multiplier(self) -> None:
        assert DEFAULT_BACKOFF_MULTIPLIER == 2.0

    def test_default_max_delay(self) -> None:
        assert DEFAULT_MAX_DELAY == 30.0

    def test_default_delivery_timeout(self) -> None:
        assert DEFAULT_DELIVERY_TIMEOUT == 30.0


class TestHttpDeliveryAdapterInit:
    """HttpDeliveryAdapter accepts configurable retry parameters (SYNC-05-002)."""

    def test_default_params(self) -> None:
        adapter = HttpDeliveryAdapter()
        assert adapter._max_retries == DEFAULT_MAX_RETRIES
        assert adapter._initial_delay == DEFAULT_INITIAL_DELAY
        assert adapter._backoff_multiplier == DEFAULT_BACKOFF_MULTIPLIER
        assert adapter._max_delay == DEFAULT_MAX_DELAY
        assert adapter._timeout == DEFAULT_DELIVERY_TIMEOUT

    def test_custom_params(self) -> None:
        adapter = HttpDeliveryAdapter(
            max_retries=5,
            initial_delay=1.0,
            backoff_multiplier=3.0,
            max_delay=60.0,
            timeout=10.0,
        )
        assert adapter._max_retries == 5
        assert adapter._initial_delay == 1.0
        assert adapter._backoff_multiplier == 3.0
        assert adapter._max_delay == 60.0
        assert adapter._timeout == 10.0

    def test_zero_retries_disables_retry(self) -> None:
        adapter = HttpDeliveryAdapter(max_retries=0)
        assert adapter._max_retries == 0


class TestDeliverySuccess:
    """Successful delivery requires no retries."""

    def test_delivers_on_first_attempt(self) -> None:
        adapter = HttpDeliveryAdapter(max_retries=2, initial_delay=0.0)

        mock_response = MagicMock()
        mock_response.status_code = 202
        mock_response.raise_for_status = MagicMock()

        with patch(
            "httpx2.AsyncClient.post", new_callable=AsyncMock
        ) as mock_post:
            mock_post.return_value = mock_response
            asyncio.run(adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI]))

        mock_post.assert_called_once()

    def test_delivers_to_all_recipients(self) -> None:
        adapter = HttpDeliveryAdapter(max_retries=0, initial_delay=0.0)
        recipients = [
            "https://example.org/actors/alice",
            "https://example.org/actors/bob",
        ]

        mock_response = MagicMock()
        mock_response.status_code = 202
        mock_response.raise_for_status = MagicMock()

        with patch(
            "httpx2.AsyncClient.post", new_callable=AsyncMock
        ) as mock_post:
            mock_post.return_value = mock_response
            asyncio.run(adapter.emit(ACTIVITY_ID, BODY, recipients))

        assert mock_post.call_count == 2

    @pytest.mark.spec("OX-12-009")
    def test_posts_to_the_held_inbox_and_derives_only_the_rest(self) -> None:
        """The held inbox wins; a recipient with none gets the derived one."""
        adapter = HttpDeliveryAdapter(max_retries=0, initial_delay=0.0)
        held = "https://example.org/actors/alice"
        bare = "https://example.org/actors/bob"

        mock_response = MagicMock()
        mock_response.status_code = 202
        mock_response.raise_for_status = MagicMock()

        with patch(
            "httpx2.AsyncClient.post", new_callable=AsyncMock
        ) as mock_post:
            mock_post.return_value = mock_response
            asyncio.run(
                adapter.emit(
                    ACTIVITY_ID,
                    BODY,
                    [held, bare],
                    inboxes={held: "https://boxes.example/alice-in"},
                )
            )

        assert [call.args[0] for call in mock_post.call_args_list] == [
            "https://boxes.example/alice-in",
            f"{bare}/inbox/",
        ]

    @pytest.mark.spec("AKM-01-003")
    def test_a_co_located_recipient_is_posted_to_its_inbox(self) -> None:
        """An actor this node hosts gets an inbox POST, like any remote one."""
        from vultron.adapters.driven.actor_hosts import canonical_actor_uri

        adapter = HttpDeliveryAdapter(max_retries=0, initial_delay=0.0)
        local = canonical_actor_uri("co-located-peer")

        mock_response = MagicMock()
        mock_response.status_code = 202
        mock_response.raise_for_status = MagicMock()

        with patch(
            "httpx2.AsyncClient.post", new_callable=AsyncMock
        ) as mock_post:
            mock_post.return_value = mock_response
            asyncio.run(adapter.emit(ACTIVITY_ID, BODY, [local]))

        assert [call.args[0] for call in mock_post.call_args_list] == [
            f"{local}/inbox/"
        ]


class TestDeliveryRetry:
    """Failed delivery is retried with exponential backoff (SYNC-05-001)."""

    def test_retries_on_failure_then_succeeds(self) -> None:
        adapter = HttpDeliveryAdapter(
            max_retries=2, initial_delay=0.0, backoff_multiplier=2.0
        )

        success_response = MagicMock()
        success_response.status_code = 202
        success_response.raise_for_status = MagicMock()

        call_count = 0

        async def side_effect(*args: object, **kwargs: object) -> MagicMock:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise httpx.ConnectError("connection refused")
            return success_response

        with patch("httpx2.AsyncClient.post", side_effect=side_effect):
            with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                asyncio.run(adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI]))

        assert call_count == 3
        assert mock_sleep.call_count == 2

    @pytest.mark.spec("SYNC-05-001")
    def test_exponential_backoff_delay_sequence(self) -> None:
        adapter = HttpDeliveryAdapter(
            max_retries=3,
            initial_delay=1.0,
            backoff_multiplier=2.0,
            max_delay=100.0,
        )
        sleep_calls: list[float] = []

        async def fail(*args: object, **kwargs: object) -> Never:
            raise httpx.ConnectError("always fails")

        async def fake_sleep(delay: float) -> None:
            sleep_calls.append(delay)

        with patch("httpx2.AsyncClient.post", side_effect=fail):
            with patch("asyncio.sleep", side_effect=fake_sleep):
                with patch("random.uniform", return_value=0.0):
                    with pytest.raises(DeliveryError):  # ruff-baseline #3353
                        asyncio.run(
                            adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI])
                        )

        # 3 retries → 3 sleep calls with delays 1.0, 2.0, 4.0 (jitter zeroed)
        assert sleep_calls == [1.0, 2.0, 4.0]

    def test_delay_capped_at_max_delay(self) -> None:
        adapter = HttpDeliveryAdapter(
            max_retries=5,
            initial_delay=10.0,
            backoff_multiplier=10.0,
            max_delay=30.0,
        )
        sleep_calls: list[float] = []

        async def fail(*args: object, **kwargs: object) -> Never:
            raise httpx.ConnectError("always fails")

        async def fake_sleep(delay: float) -> None:
            sleep_calls.append(delay)

        with patch("httpx2.AsyncClient.post", side_effect=fail):
            with patch("asyncio.sleep", side_effect=fake_sleep):
                with patch("random.uniform", return_value=0.0):
                    with pytest.raises(DeliveryError):  # ruff-baseline #3353
                        asyncio.run(
                            adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI])
                        )

        # All delays after the first should be capped at max_delay (jitter zeroed)
        for delay in sleep_calls[1:]:
            assert delay <= 30.0

    def test_exhaust_retries_logs_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        adapter = HttpDeliveryAdapter(
            max_retries=1, initial_delay=0.0, backoff_multiplier=1.0
        )

        async def fail(*args: object, **kwargs: object) -> Never:
            raise httpx.ConnectError("always fails")

        with patch("httpx2.AsyncClient.post", side_effect=fail):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                with caplog.at_level("ERROR"):
                    with pytest.raises(DeliveryError):  # ruff-baseline #3353
                        asyncio.run(
                            adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI])
                        )

        assert any("Failed to deliver" in r.message for r in caplog.records)

    def test_one_failed_recipient_does_not_block_others(self) -> None:
        """Delivery failure for one recipient does not abort others; raises after all attempted."""
        adapter = HttpDeliveryAdapter(max_retries=0, initial_delay=0.0)

        delivered: list[str] = []

        async def side_effect(url: str, **kwargs: object) -> MagicMock:
            if "alice" in url:
                raise httpx.ConnectError("alice unreachable")
            resp = MagicMock()
            resp.status_code = 202
            resp.raise_for_status = MagicMock()
            delivered.append(url)
            return resp

        recipients = [
            "https://example.org/actors/alice",
            "https://example.org/actors/bob",
        ]

        with patch("httpx2.AsyncClient.post", side_effect=side_effect):
            with pytest.raises(DeliveryError):  # ruff-baseline #3353
                asyncio.run(adapter.emit(ACTIVITY_ID, BODY, recipients))

        # bob was still delivered to before the exception was raised
        assert len(delivered) == 1
        assert "bob" in delivered[0]

    def test_exhaust_retries_raises(self) -> None:
        """emit() raises after all retries are exhausted so outbox_handler can requeue
        (OX-05-002)."""
        adapter = HttpDeliveryAdapter(
            max_retries=1, initial_delay=0.0, backoff_multiplier=1.0
        )

        async def fail(*args: object, **kwargs: object) -> Never:
            raise httpx.ConnectError("always fails")

        with patch("httpx2.AsyncClient.post", side_effect=fail):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                with pytest.raises(DeliveryError):  # ruff-baseline #3353
                    asyncio.run(
                        adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI])
                    )

    def test_4xx_raises_delivery_error_immediately_without_retry(self) -> None:
        """HTTP 4xx is terminal: DeliveryError raised on first attempt, no retries, no
        sleep (OX-13-005 AC-2/AC-4)."""
        adapter = HttpDeliveryAdapter(max_retries=3, initial_delay=0.0)
        call_count = 0

        async def four_xx(*args: object, **kwargs: object) -> MagicMock:
            nonlocal call_count
            call_count += 1
            mock_resp = MagicMock()
            mock_resp.status_code = 422
            mock_resp.raise_for_status.side_effect = httpx.HTTPStatusError(
                "422 Unprocessable Entity",
                request=MagicMock(),
                response=mock_resp,
            )
            return mock_resp

        with patch("httpx2.AsyncClient.post", side_effect=four_xx):
            with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                with pytest.raises(DeliveryError):  # ruff-baseline #3353
                    asyncio.run(
                        adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI])
                    )

        assert call_count == 1, "4xx must not consume retry slots"
        mock_sleep.assert_not_called()

    def test_5xx_retries_up_to_max_retries(self) -> None:
        """HTTP 5xx is retryable: exhausts all retry slots (OX-13-005 AC-4)."""
        adapter = HttpDeliveryAdapter(
            max_retries=2, initial_delay=0.0, backoff_multiplier=1.0
        )
        call_count = 0

        async def five_xx(*args: object, **kwargs: object) -> MagicMock:
            nonlocal call_count
            call_count += 1
            mock_resp = MagicMock()
            mock_resp.status_code = 503
            mock_resp.raise_for_status.side_effect = httpx.HTTPStatusError(
                "503 Service Unavailable",
                request=MagicMock(),
                response=mock_resp,
            )
            return mock_resp

        with patch("httpx2.AsyncClient.post", side_effect=five_xx):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                with pytest.raises(DeliveryError):  # ruff-baseline #3353
                    asyncio.run(
                        adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI])
                    )

        assert call_count == 3, "5xx must exhaust max_retries + 1 = 3 attempts"

    def test_zero_retries_attempts_once_only(self) -> None:
        adapter = HttpDeliveryAdapter(max_retries=0, initial_delay=0.0)

        call_count = 0

        async def fail(*args: object, **kwargs: object) -> Never:
            nonlocal call_count
            call_count += 1
            raise httpx.ConnectError("always fails")

        with patch("httpx2.AsyncClient.post", side_effect=fail):
            with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                with __import__("pytest").raises(Exception):
                    asyncio.run(
                        adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI])
                    )

        assert call_count == 1
        mock_sleep.assert_not_called()


class TestTimeoutParameter:
    """AC-1/AC-4: timeout parameter is configurable and flows through to client.post
    (SYNC-05-004)."""

    def test_timeout_stored_at_default(self) -> None:
        adapter = HttpDeliveryAdapter()
        assert adapter._timeout == DEFAULT_DELIVERY_TIMEOUT

    def test_custom_timeout_stored(self) -> None:
        adapter = HttpDeliveryAdapter(timeout=10.0)
        assert adapter._timeout == 10.0

    def test_timeout_flows_to_post_call(self) -> None:
        """emit() passes self._timeout to client.post (AC-1, AC-4)."""
        adapter = HttpDeliveryAdapter(timeout=15.0)

        mock_response = MagicMock()
        mock_response.status_code = 202
        mock_response.raise_for_status = MagicMock()

        with patch(
            "httpx2.AsyncClient.post", new_callable=AsyncMock
        ) as mock_post:
            mock_post.return_value = mock_response
            asyncio.run(adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI]))

        call_kwargs = mock_post.call_args.kwargs
        assert call_kwargs.get("timeout") == 15.0


class TestJitter:
    """AC-2/AC-4: random jitter is added to retry sleep (SYNC-05-004)."""

    def test_jitter_applied_before_retry_sleep(self) -> None:
        """asyncio.sleep is called with delay + jitter on a retry (AC-2, AC-4)."""
        adapter = HttpDeliveryAdapter(
            max_retries=1, initial_delay=1.0, backoff_multiplier=1.0
        )
        sleep_calls: list[float] = []

        success_response = MagicMock()
        success_response.status_code = 202
        success_response.raise_for_status = MagicMock()

        call_count = 0

        async def fail_then_succeed(
            *args: object, **kwargs: object
        ) -> MagicMock:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise httpx.ConnectError("first attempt fails")
            return success_response

        async def fake_sleep(delay: float) -> None:
            sleep_calls.append(delay)

        with patch("httpx2.AsyncClient.post", side_effect=fail_then_succeed):
            with patch("asyncio.sleep", side_effect=fake_sleep):
                with patch(
                    "random.uniform", return_value=0.25
                ) as mock_uniform:
                    asyncio.run(
                        adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI])
                    )

        mock_uniform.assert_called_once_with(0, 0.5)
        assert len(sleep_calls) == 1
        assert sleep_calls[0] == 1.0 + 0.25

    def test_no_sleep_on_success_first_attempt(self) -> None:
        """No sleep is called when delivery succeeds on the first attempt."""
        adapter = HttpDeliveryAdapter(max_retries=2, initial_delay=1.0)

        mock_response = MagicMock()
        mock_response.status_code = 202
        mock_response.raise_for_status = MagicMock()

        with patch(
            "httpx2.AsyncClient.post", new_callable=AsyncMock
        ) as mock_post:
            mock_post.return_value = mock_response
            with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                asyncio.run(adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI]))

        mock_sleep.assert_not_called()


class TestConnectionPoolLimits:
    """AC-3: emit() constructs httpx.AsyncClient with explicit pool limits (SYNC-05-004)."""

    def test_connection_pool_limits_applied(self) -> None:
        """httpx.AsyncClient is constructed with max_connections=20, max_keepalive=5."""
        adapter = HttpDeliveryAdapter()

        mock_response = MagicMock()
        mock_response.status_code = 202
        mock_response.raise_for_status = MagicMock()

        mock_client = MagicMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_response)

        with patch("httpx2.AsyncClient", return_value=mock_client) as mock_cls:
            asyncio.run(adapter.emit(ACTIVITY_ID, BODY, [RECIPIENT_URI]))

        mock_cls.assert_called_once()
        call_kwargs = mock_cls.call_args.kwargs
        assert "limits" in call_kwargs
        limits = call_kwargs["limits"]
        assert limits.max_connections == 20
        assert limits.max_keepalive_connections == 5
