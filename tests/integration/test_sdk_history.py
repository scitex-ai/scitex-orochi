"""WebSocket history queries on an SDK connection used for live messages."""

import asyncio
import os
import secrets
from contextlib import aclosing

import pytest
from websockets.asyncio.server import serve

from scitex_orochi import OrochiClient
from scitex_orochi._server import OrochiServer
from scitex_orochi._store import MessageStore


@pytest.fixture
def local_credential():
    name = "SCITEX_OROCHI_ADMIN_TOKEN"
    previous = os.environ.get(name)
    credential = secrets.token_urlsafe(16)
    os.environ[name] = credential
    try:
        yield credential
    finally:
        if previous is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = previous


async def test_history_after_send_preserves_live_messages(local_credential):
    # Arrange
    channel = "#results"
    hub = OrochiServer("127.0.0.1", 0)
    hub.store = MessageStore(":memory:")
    await hub.store.open()
    try:
        async with (
            asyncio.timeout(8),
            serve(hub._handle_connection, "127.0.0.1", 0) as server,
        ):
            settings = {
                "host": "127.0.0.1",
                "port": server.sockets[0].getsockname()[1],
                "channels": [channel],
                "token": local_credential,
            }
            async with (
                OrochiClient("sender", **settings) as sender,
                OrochiClient("reader", **settings) as reader,
            ):
                # Act
                await sender.send(channel, "first result")
                sent_history = await sender.query_history(channel)
                received_history = await reader.query_history(channel)
                agents = await reader.who()
                async with aclosing(reader.listen()) as live:
                    event = await anext(live)
    finally:
        await hub.store.close()

    # Assert
    assert (
        [row["content"] for row in sent_history],
        [row["content"] for row in received_history],
        set(agents),
        event.content,
    ) == (["first result"], ["first result"], {"sender", "reader"}, "first result")
