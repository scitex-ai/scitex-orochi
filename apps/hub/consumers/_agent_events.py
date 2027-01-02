"""Channel-layer events delivered to agent WebSocket connections."""

from ._groups import log
from ._helpers import _is_dm_participant_by_member


class AgentEventsMixin:
    """Forward channel-layer events to an agent connection where permitted."""

    async def chat_message(self, event):
        """Handle chat.message from channel layer — forward to WebSocket client.

        Spec v3 §3.2/§3.3 — DM events are forwarded only if this
        connection's principal (``WorkspaceMember``) is a participant of
        the DM channel. Group events keep the 90158bc agent_meta filter.
        """
        ch_name = event.get("channel", "")
        is_dm = event.get("kind") == "dm" or ch_name.startswith("dm:")

        if is_dm:
            allowed = await _is_dm_participant_by_member(
                channel_name=ch_name,
                workspace_id=self.workspace_id,
                member_id=getattr(self, "workspace_member_id", None),
            )
            if not allowed:
                return
        else:
            # Group channels: subscription filter. Subscription is strictly
            # opt-in: no membership → no group receipt. Per-DM delivery is
            # still governed by the DM-participant check above.
            agent_channels = getattr(self, "agent_meta", {}).get("channels", [])
            if ch_name not in agent_channels:
                return
            # mention-only filter (todo#406 Phase 2): if this channel was
            # subscribed with mention_only=True, only forward the message
            # when @<agent_name> appears in the text.
            mention_only_channels = getattr(self, "_mention_only_channels", set())
            if ch_name in mention_only_channels:
                text = event.get("text") or ""
                if f"@{self.agent_name}" not in text:
                    return
        await self.send_json(
            {
                "type": "message",
                "id": event.get("id"),
                "sender": event["sender"],
                "sender_type": event.get("sender_type", "human"),
                "channel": event["channel"],
                "text": event["text"],
                "ts": event.get("ts"),
                "metadata": event.get("metadata", {}),
            }
        )

    # --- channel-layer events ignored on the agent socket ----------------

    async def agent_singleton_evict(self, event):
        """scitex-orochi#255 — close this WS because a newer/older twin won.

        Sent to the LOSING incumbent socket from the connect handler of a
        challenger that wins the singleton-cardinality decision. The
        message-name uses an underscore (``agent_singleton_evict``)
        because Channels rewrites the dotted ``agent.singleton_evict``
        type into this method name.
        """
        code = int(event.get("code") or 4409)
        reason = str(event.get("reason") or "duplicate_identity")
        log.info(
            "Closing WS for %s by singleton-eviction (code=%d reason=%s)",
            getattr(self, "agent_name", "?"),
            code,
            reason,
        )
        try:
            await self.close(code=code, reason=reason)
        except TypeError:
            # Some versions of channels.AsyncJsonWebsocketConsumer.close
            # don't accept a `reason` kwarg — fall back to code-only.
            await self.close(code=code)

    async def agent_presence(self, event):
        pass

    async def agent_info(self, event):
        pass

    async def agent_pong(self, event):
        pass

    async def system_message(self, event):
        pass

    async def a2a_dispatch(self, event):
        """A2A dispatch envelope from the hub bridge — forward to WS.

        Triggered by ``group_send(agent_<ws>_<name>, {"type":"a2a.dispatch",
        "reply_id":..., "body":...})`` in
        :func:`hub.views.api._a2a_dispatch.api_a2a_dispatch`.

        The agent's MCP side handles this WS frame, calls its own
        a2a-handler logic, then POSTs the reply to ``/api/a2a/reply/``
        with the same ``reply_id`` to unblock the bridge waiter.
        """
        await self.send_json(
            {
                "type": "a2a.dispatch",
                "reply_id": event.get("reply_id"),
                "body": event.get("body"),
            }
        )

    async def agent_subs_refresh(self, event):
        """Re-sync ``agent_meta["channels"]`` from DB (#282).

        Delegates to :func:`handle_agent_subs_refresh` in
        ``_agent_refresh`` to keep this file under the 512-line cap.
        """
        from ._agent_refresh import handle_agent_subs_refresh

        await handle_agent_subs_refresh(self, event)

    # --- channel-layer events forwarded to the agent WebSocket -----------

    async def _is_channel_visible(self, ch_name: str) -> bool:
        """Issue #277 — read-side ACL: apply the chat.message filter shape.

        Mirrors ``chat_message`` (DM participant check for dm:* channels,
        subscription-membership check for group channels) so thread /
        reaction / edit / delete fan-out cannot leak cross-channel.
        The write-side companion is #276 / PR #279.
        """
        is_dm = ch_name.startswith("dm:")
        if is_dm:
            return await _is_dm_participant_by_member(
                channel_name=ch_name,
                workspace_id=self.workspace_id,
                member_id=getattr(self, "workspace_member_id", None),
            )
        agent_channels = getattr(self, "agent_meta", {}).get("channels", [])
        return ch_name in agent_channels

    async def reaction_update(self, event):
        """Forward reaction add/remove events to agent WebSocket.

        Agents need to know when a human reacts to one of their messages
        so reactions can serve as lightweight acknowledgements (e.g.
        thumbs-up to mean "received, no further action needed") without
        having to write a full reply.
        """
        ch_name = event.get("channel", "")
        if ch_name and not await self._is_channel_visible(ch_name):
            return
        await self.send_json(
            {
                "type": "reaction_update",
                "message_id": event["message_id"],
                "emoji": event["emoji"],
                "reactor": event["reactor"],
                "action": event["action"],
            }
        )

    async def message_edit(self, event):
        ch_name = event.get("channel", "")
        if ch_name and not await self._is_channel_visible(ch_name):
            return
        await self.send_json(
            {
                "type": "message_edit",
                "message_id": event["message_id"],
                "sender": event["sender"],
                "channel": ch_name,
                "text": event["text"],
                "edited_at": event.get("edited_at"),
            }
        )

    async def message_delete(self, event):
        ch_name = event.get("channel", "")
        if ch_name and not await self._is_channel_visible(ch_name):
            return
        await self.send_json(
            {
                "type": "message_delete",
                "message_id": event["message_id"],
                "sender": event["sender"],
                "channel": ch_name,
            }
        )

    async def thread_reply(self, event):
        """Forward thread reply events to agent WebSocket.

        The MCP sidecar rewrites thread_reply into a message with parent
        context, so agents can recognise and respond to threaded replies.
        """
        ch_name = event.get("channel", "")
        if ch_name and not await self._is_channel_visible(ch_name):
            return
        await self.send_json(
            {
                "type": "thread_reply",
                "parent_id": event["parent_id"],
                "reply_id": event["reply_id"],
                "sender": event["sender"],
                "sender_type": event.get("sender_type", "human"),
                "channel": ch_name,
                "text": event.get("text", ""),
                "ts": event.get("ts"),
                "metadata": event.get("metadata", {}),
            }
        )
