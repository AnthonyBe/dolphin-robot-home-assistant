"""Tests for reconnecting when the AWS IoT connection stays down."""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

from custom_components.mydolphin_plus.common.connectivity_status import (
    ConnectivityStatus,
)
from custom_components.mydolphin_plus.common.consts import AWS_RECONNECT_GRACE
from custom_components.mydolphin_plus.managers.coordinator import (
    MyDolphinPlusCoordinator,
)

if TYPE_CHECKING:
    from collections.abc import Coroutine

ENTRY_ID = "entry-id"


class FakeAWSClient:
    """AWS client that records calls."""

    def __init__(self, status: ConnectivityStatus | None) -> None:
        """Start with the given status."""
        self.status = status
        self.updates = 0

    async def update(self) -> None:
        """Count shadow refreshes."""
        self.updates += 1

    async def terminate(self) -> None:
        """Disconnect."""
        self.status = ConnectivityStatus.DISCONNECTED


class FakeEntry:
    """Config entry that keeps the background tasks it is given."""

    def __init__(self) -> None:
        """Start with no tasks."""
        self.tasks: list[tuple[str, Coroutine[Any, Any, None]]] = []

    def async_create_background_task(
        self, _hass: object, target: Coroutine[Any, Any, None], name: str
    ) -> None:
        """Keep the task instead of running it."""
        self.tasks.append((name, target))


def _make_coordinator(
    aws_status: ConnectivityStatus | None,
) -> MyDolphinPlusCoordinator:
    coordinator = MyDolphinPlusCoordinator.__new__(MyDolphinPlusCoordinator)
    coordinator.hass = object()
    coordinator.config_entry = FakeEntry()
    coordinator._config_manager = SimpleNamespace(entry_id=ENTRY_ID)
    coordinator._aws_client = FakeAWSClient(aws_status)
    coordinator._reconnection_attempts = 0
    coordinator._reauth_in_progress = False
    coordinator._reconnect_pending = False
    coordinator._aws_down_since = None

    return coordinator


def _close_tasks(coordinator: MyDolphinPlusCoordinator) -> None:
    for _name, target in coordinator.config_entry.tasks:
        target.close()


@pytest.mark.asyncio
async def test_closed_connection_starts_down_timer() -> None:
    """AWS closing the connection starts the timer; reconnecting clears it."""
    coordinator = _make_coordinator(ConnectivityStatus.DISCONNECTED)

    await coordinator._on_aws_client_status_changed(
        ENTRY_ID, ConnectivityStatus.DISCONNECTED
    )
    assert coordinator._aws_down_since is not None

    await coordinator._on_aws_client_status_changed(
        ENTRY_ID, ConnectivityStatus.CONNECTED
    )
    assert coordinator._aws_down_since is None


def test_watchdog_reconnects_after_grace() -> None:
    """A connection down past the grace period with no retry gets one."""
    coordinator = _make_coordinator(ConnectivityStatus.DISCONNECTED)
    grace = AWS_RECONNECT_GRACE.total_seconds()
    coordinator._aws_down_since = time.monotonic() - grace - 1

    coordinator._reconnect_if_stuck()

    tasks = coordinator.config_entry.tasks
    assert [name for name, _target in tasks] == ["mydolphin_plus_aws_reconnect"]
    # Restarts the timer so the next poll does not start a second retry
    assert time.monotonic() - coordinator._aws_down_since < grace

    _close_tasks(coordinator)


@pytest.mark.parametrize(
    ("down_for", "pending", "reauth"),
    [
        pytest.param(None, False, False, id="connected"),
        pytest.param(10, False, False, id="within-grace"),
        pytest.param(600, True, False, id="retry-under-way"),
        pytest.param(600, False, True, id="reauth-in-progress"),
    ],
)
def test_watchdog_leaves_connection_alone(
    down_for: int | None, *, pending: bool, reauth: bool
) -> None:
    """No retry while connected, within the grace period, or already handled."""
    coordinator = _make_coordinator(ConnectivityStatus.DISCONNECTED)
    coordinator._reconnect_pending = pending
    coordinator._reauth_in_progress = reauth

    if down_for is not None:
        coordinator._aws_down_since = time.monotonic() - down_for

    coordinator._reconnect_if_stuck()

    assert coordinator.config_entry.tasks == []


@pytest.mark.asyncio
async def test_one_retry_at_a_time() -> None:
    """A failure during a retry does not start a second one."""
    coordinator = _make_coordinator(ConnectivityStatus.FAILED)
    calls = 0

    async def fake_reconnect() -> None:
        nonlocal calls
        calls += 1
        await coordinator._handle_connection_failure()

    coordinator._reconnect = fake_reconnect

    await coordinator._handle_connection_failure()

    assert calls == 1
    assert coordinator._reconnect_pending is False


@pytest.mark.asyncio
async def test_finished_retry_restarts_down_timer() -> None:
    """After a retry the new connection gets the full grace period."""
    coordinator = _make_coordinator(ConnectivityStatus.DISCONNECTED)
    coordinator._aws_down_since = time.monotonic() - 3600

    async def fake_reconnect() -> None:
        return None

    coordinator._reconnect = fake_reconnect

    await coordinator._handle_connection_failure()

    grace = AWS_RECONNECT_GRACE.total_seconds()
    assert time.monotonic() - coordinator._aws_down_since < grace
