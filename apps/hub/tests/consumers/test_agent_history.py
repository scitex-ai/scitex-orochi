"""Django history requests from the SDK."""

import json

from django.test import TestCase

from apps.hub.models import (
    Channel,
    ChannelMembership,
    DMParticipant,
    Message,
    Workspace,
    WorkspaceMember,
)
from django.contrib.auth.models import User


class AgentHistoryTest(TestCase):
    def setUp(self):
        from apps.hub.consumers._agent import AgentConsumer

        self.workspace = Workspace.objects.create(name="history-workspace")
        self.user = User.objects.create(username="agent-history-reader")
        member = WorkspaceMember.objects.create(
            workspace=self.workspace, user=self.user, role="member"
        )
        self.consumer = AgentConsumer()
        self.consumer.workspace_id = self.workspace.id
        self.consumer.workspace_member_id = member.id
        self.consumer.workspace_member = member
        self.consumer.agent_name = "history-reader"

    def _history(self, channel, *, limit=50):
        import asyncio
        from types import SimpleNamespace

        from asgiref.sync import async_to_sync

        from scitex_orochi._client import OrochiClient

        async def query():
            frames = asyncio.Queue()

            async def send_to_client(frame):
                await frames.put(json.dumps(frame))

            async def send_to_server(raw):
                await self.consumer.receive_json(json.loads(raw))

            self.consumer.send_json = send_to_client
            client = OrochiClient("history-reader", ws_path="/ws/agent/")
            client._ws = SimpleNamespace(send=send_to_server, recv=frames.get)
            return await client.query_history(channel, limit=limit)

        return async_to_sync(query)()

    def test_history_returns_latest_visible_message_in_workspace(self):
        # Arrange
        from django.utils import timezone

        from apps.hub.models import MessageThread

        channel = Channel.objects.create(workspace=self.workspace, name="#plants")
        ChannelMembership.objects.create(
            channel=channel, user=self.user, mention_only=True
        )
        other_workspace = Workspace.objects.create(name="other-history-workspace")
        other = Channel.objects.create(workspace=other_workspace, name="#plants")
        ChannelMembership.objects.create(channel=other, user=self.user)
        parent = Message.objects.create(
            workspace=self.workspace,
            channel=channel,
            sender="worker",
            content="@history-reader First result.",
        )
        Message.objects.create(
            workspace=self.workspace,
            channel=channel,
            sender="worker",
            content="@history-reader Second result.",
        )
        reply = Message.objects.create(
            workspace=self.workspace,
            channel=channel,
            sender="worker",
            content="@history-reader Thread reply.",
        )
        MessageThread.objects.create(parent=parent, reply=reply)
        Message.objects.create(
            workspace=self.workspace,
            channel=channel,
            sender="worker",
            content="@history-reader Deleted result.",
            deleted_at=timezone.now(),
        )
        Message.objects.create(
            workspace=self.workspace,
            channel=channel,
            sender="worker",
            content="@History-reader Different recipient.",
        )
        Message.objects.create(
            workspace=other_workspace,
            channel=other,
            sender="worker",
            content="@history-reader Other workspace.",
        )

        # Act
        rows = self._history("plants", limit=1)

        # Assert
        assert [row["content"] for row in rows] == ["@history-reader Second result."]

    def test_write_only_member_receives_no_history(self):
        # Arrange
        channel = Channel.objects.create(workspace=self.workspace, name="#write-only")
        ChannelMembership.objects.create(
            channel=channel, user=self.user, can_read=False
        )
        Message.objects.create(
            workspace=self.workspace,
            channel=channel,
            sender="worker",
            content="Result.",
        )

        # Act
        rows = self._history(channel.name)

        # Assert
        assert rows == []

    def test_dm_participant_can_read_saved_messages(self):
        # Arrange
        channel = Channel.objects.create(
            workspace=self.workspace, name="dm:reader|sender", kind=Channel.KIND_DM
        )
        DMParticipant.objects.create(
            channel=channel,
            member=self.consumer.workspace_member,
            principal_type=DMParticipant.PRINCIPAL_AGENT,
            identity_name=self.consumer.agent_name,
        )
        Message.objects.create(
            workspace=self.workspace,
            channel=channel,
            sender="sender",
            content="Result.",
        )

        # Act
        rows = self._history(channel.name)

        # Assert
        assert [row["content"] for row in rows] == ["Result."]

    def test_dm_history_requires_participation(self):
        # Arrange
        channel = Channel.objects.create(
            workspace=self.workspace, name="dm:sender|reader", kind=Channel.KIND_DM
        )
        Message.objects.create(
            workspace=self.workspace,
            channel=channel,
            sender="worker",
            content="Result.",
        )
        ChannelMembership.objects.create(channel=channel, user=self.user)

        # Act
        rows = self._history(channel.name)

        # Assert
        assert rows == []
