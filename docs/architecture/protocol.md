# Event protocol

How a client and a server talk live. Core and the gateway both speak it, and both must pass
[the same tests](../../dev/tests/integration/test_protocol.py). Everything else goes over HTTP.

A channel is called a *room* in the API.

## Connecting

1. `GET /api/server` answers with the server's name, how people can join, and `realtime_url`. If
   that is null, use the address the answer came from, with `ws` instead of `http`.
2. Open a WebSocket to `<realtime_url>/ws?token=<access token>`.
3. Load `GET /api/state`: the server's settings, channels, roles and members, what the person may
   do, and which channels have unread messages.

One connection carries every channel the person may see. When that changes, the server adjusts the
connection by itself.

A refused connection gets HTTP 403. HTTP 503 means the gateway cannot reach core or Redis at the
moment.

The access token is only checked when connecting. After that, the session behind it is checked with
every message, at once when something about the person changes, and every `ACCESS_RECHECK_SECONDS`
(30 by default).

## From the client

Every message is one JSON object, sent as text and at most 64 KB.

| `event` | Fields | Meaning |
| --- | --- | --- |
| `send_message` | `room_id`, `content`, `nonce`, `attachments` | Send a message. It needs `content` (up to 4000 characters) or `attachments`, such as `[{"upload_id": "…"}]`. |
| `typing` | `room_id` | The person is writing. Passed on at most every 2 seconds. |
| `ping` | none | Answered with `pong`. Browsers cannot see the pings below, so they use this to notice a dead connection. |

**`nonce`** is a text of up to 64 characters that the client picks, different for every message.
Sending the same nonce again never saves the message twice, so a client that is unsure simply sends
again. Without a nonce that protection is missing.

Editing, deleting and reacting go over HTTP, because only new messages need to be sent again after a
lost connection.

## From the server

| `event` | Fields | Sent to |
| --- | --- | --- |
| `new_message` | `message` | The channel; again if the sender repeats it, so expect the same message twice. |
| `message_updated` | `message` | The channel |
| `message_deleted` | `room_id`, `message_id` | The channel |
| `reaction_changed` | `room_id`, `message_id`, `emoji`, `user_id`, `is_added` | The channel |
| `thumbnails_ready` | `room_id`, `attachment_id`, `thumbnails` | The channel |
| `typing` | `room_id`, `user_id` | The channel, including who is typing |
| `presence_update` | `user` (`id`, `username`, `is_guest`, `pfp_urls`), `is_online` | Everyone |
| `pfp_updated` | `user_id`, `pfp_urls` | Everyone |
| `server_changed` | nothing a client should rely on | Those it concerns. Load `GET /api/state` again. |
| `error` | `detail` (text for people), `nonce` (of the refused message, or null), `retry` | The sender |
| `pong` | none | The sender |

- `message` has the same fields as in `GET /api/rooms/<ID>/messages`.
- `is_online: false` is sent when someone's last connection ends; `true` for every new one.
- `server_changed` covers channels, roles, settings, and people joining or leaving. It is sent after
  the connection itself was adjusted, so events of a new channel cannot be missed.
- `retry: true` means the server had a temporary problem: send the message again in a moment.
  `retry: false` means it will never be accepted as it is.

## When a connection ends

| Close code | Meaning | What to do |
| --- | --- | --- |
| 1008 | The session ended: signed out, removed or banned | Try to renew the session; if that fails, show the sign-in page |
| 1009 | The message was too large | Do not send it again |
| 1012 | The server is stopping, or may have missed events | Reconnect |
| 1013 | The client was reading too slowly | Reconnect |
| Anything else, or none | The connection was lost | Reconnect |

The gateway sends WebSocket pings every 20 seconds, and hangs up after 50 seconds of silence.

## Not losing messages

Events are not stored, so one can get lost with its connection. Messages are: core saves each one
before announcing it. A client therefore does this on every connection:

1. Reconnect with growing, partly random pauses, so a restart does not bring everyone back at once.
2. As soon as the connection is open, fetch `GET /api/rooms/<ID>/messages?after=<last ID>`, page by
   page, for the channel on screen, and `GET /api/state` for the unread marks of the others. Live
   events already arrive meanwhile, so there is no gap.
3. Start about 20 IDs before the last one it has. Two messages sent at the same moment can become
   visible in reverse order, and this catches the late one.
4. Show each message ID once, however often it arrives.
5. Send every message that has not come back as `new_message` or `error` again, with its old nonce.

[connection.js](../../apps/web/src/lib/connection.js) and
[timeline.svelte.js](../../apps/web/src/state/timeline.svelte.js) do this in the browser, and
[chat_client.py](../../dev/chat_client.py) in the tests.

## Changing it

Clients ignore events and fields they do not know, so adding some is safe. Removing or changing one
needs a new path (`/ws/v2`) next to the old, because installed clients update later than servers.
