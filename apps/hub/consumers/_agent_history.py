"""History requests over the workspace-authenticated agent WebSocket."""

import re

from channels.db import database_sync_to_async
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.hub.models import Channel, Message, MessageThread, normalize_channel_name

from ._helpers import ABOLISHED_AGENT_CHANNELS


async def handle_history(consumer, content):
    ref = content.get("id")
    try:
        channel, since, limit = _history_parameters(content.get("payload", {}))
    except ValueError as exc:
        await consumer.send_json(
            {
                "type": "error",
                "sender": "orochi-server",
                "payload": {"ref": ref, "message": str(exc)},
            }
        )
        return

    history = await _read_history(consumer, channel, since, limit)
    await consumer.send_json(
        {
            "type": "message",
            "sender": "orochi-server",
            "payload": {"ref": ref, "channel": channel, "history": history},
        }
    )


def _history_parameters(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("channel"), str):
        raise ValueError("History requires a channel name")
    channel = normalize_channel_name(payload["channel"])

    limit = payload.get("limit", 50)
    if type(limit) is not int or limit < 0:
        raise ValueError("History limit must be a nonnegative integer")

    raw_since = payload.get("since")
    since = None
    if raw_since is not None:
        if not isinstance(raw_since, str):
            raise ValueError("History since must be an ISO date and time")
        since = parse_datetime(raw_since)
        if since is None:
            raise ValueError("History since must be an ISO date and time")
        if timezone.is_naive(since):
            since = timezone.make_aware(since)
    return channel, since, min(limit, 500)


@database_sync_to_async
def _read_history(consumer, channel, since, limit):
    if consumer.workspace_member is None or channel in ABOLISHED_AGENT_CHANNELS:
        return []

    if channel.startswith("dm:"):
        access = Q(
            channel__kind=Channel.KIND_DM,
            channel__dm_participants__member_id=consumer.workspace_member_id,
        )
    else:
        access = Q(
            channel__kind=Channel.KIND_GROUP,
            channel__memberships__user_id=consumer.workspace_member.user_id,
            channel__memberships__can_read=True,
        ) & (
            Q(channel__memberships__mention_only=False)
            | Q(content__regex=re.escape(f"@{consumer.agent_name}"))
        )

    workspace_id = consumer.workspace_id
    thread_reply = Exists(MessageThread.objects.filter(reply_id=OuterRef("pk")))
    rows = (
        Message.objects.filter(
            access,
            workspace_id=workspace_id,
            channel__workspace_id=workspace_id,
            channel__name=channel,
            deleted_at__isnull=True,
        )
        .exclude(thread_reply)
        .order_by("-ts", "-pk")
    )
    if since is not None:
        rows = rows.filter(ts__gte=since)
    return [
        {
            "id": row.pk,
            "ts": row.ts.isoformat(),
            "channel": channel,
            "sender": row.sender,
            "sender_type": row.sender_type,
            "content": row.content,
            "metadata": row.metadata,
        }
        for row in rows[:limit]
    ]
