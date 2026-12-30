# Dynamic diagrams

## Signing in and staying signed in

```mermaid
sequenceDiagram
    actor M as Member
    participant W as web
    participant A as core: auth
    participant D as Database

    M->>W: Opens Kairo
    W->>A: POST /auth/join (guest), /auth/register or /auth/login
    A->>D: Create a session, storing only a hash of its refresh token
    A-->>W: Access token (15 minutes) and refresh token (30 days)

    loop With every request
        W->>A: Request with the access token
        A->>D: Is the session still valid?
        A-->>W: Answer
    end

    Note over W,A: Shortly before the access token expires
    W->>A: POST /auth/refresh
    A->>D: Replace the refresh token, if it is unused
    A-->>W: New pair, and the old refresh token stops working
```

## Sending a message with a file

```mermaid
sequenceDiagram
    actor S as Sender
    participant C as core
    participant F as File storage
    participant D as Database
    participant E as Event bus
    actor O as Others in the channel

    S->>C: Upload the file
    C->>C: Remove photo metadata such as location
    C->>F: Store under its content hash
    C->>D: Remember who uploaded it
    C-->>S: Upload ID

    S->>C: Message with the upload ID and a nonce
    C->>D: May the sender see the channel and write? Is the upload theirs?
    C->>D: Save message and attachment together
    C->>E: new_message
    E-->>S: new_message, with the nonce
    E-->>O: new_message

    C->>F: Store previews (in the background)
    C->>E: thumbnails_ready
    E-->>S: thumbnails_ready
    E-->>O: thumbnails_ready
```

The nonce lets the sender's app replace the message it already shows with the saved one.

## Through the gateway

```mermaid
sequenceDiagram
    actor M as Member
    participant G as gateway
    participant C as core
    participant R as Redis

    M->>G: Connect with the access token
    G->>C: Who is this, and which channels may they see?
    C-->>G: Name, session and channels 1 and 2
    G->>R: Subscribe to both, unless another connection did
    G-->>M: Connected
    G->>R: Online, and announce it

    M->>G: Message for channel 1, with a nonce
    G->>C: Pass it on for this session
    C->>C: Check session and permission, save the message
    C->>R: new_message
    R-->>G: new_message
    G-->>M: new_message

    loop Every 30 seconds
        G->>C: What may they see now?
        G->>R: Renew the entry for being online
    end
```

## Changing who sees a channel

```mermaid
sequenceDiagram
    actor S as Admin
    participant C as core
    participant R as Redis
    participant G as gateway
    actor M as Member

    S->>C: Give the member a role
    C->>C: Is the admin's rank above the role and the member?
    C->>R: server_changed, for this member
    R-->>G: server_changed
    G->>C: What may they see now?
    C-->>G: Channels 1, 2 and 3
    G->>R: Subscribe to channel 3
    G-->>M: server_changed
    M->>C: GET /api/state
    C-->>M: Channel 3 is in the list
```

Taking access away works the same way. Someone who was kicked or banned loses the session, and the
connection closes at that moment.

## Stopping a copy without losing a message

```mermaid
sequenceDiagram
    actor M as Member
    participant A as gateway 1
    participant B as gateway 2
    participant C as core

    M->>A: Message with nonce n1
    A->>C: Pass it on
    C->>C: Save it
    Note over A: Stops before the answer gets back
    Note over M: Not confirmed, so it is kept

    M->>B: Reconnect
    M->>C: GET /api/rooms/1/messages, from just before the last known ID
    C-->>M: Everything missed, including n1
    Note over M: n1 was saved, so it is confirmed

    opt n1 was not among them
        M->>B: The same message again, with nonce n1
        B->>C: Pass it on
        C->>C: Save it, unless n1 exists already
    end
```

The [tests](../../../dev/README.md) stop and kill copies of the gateway, core and Redis in the
middle of a chat to check exactly this.

## Joining a call (phase 5)

```mermaid
sequenceDiagram
    actor M as Member
    participant C as core: voice
    participant V as voice (LiveKit)
    actor O as Others in the call

    M->>C: Join the call in this channel
    C->>C: May they see the channel?
    C-->>M: Signed ticket and the address of voice
    M->>V: Connect with the ticket
    V->>V: Check the signature
    M->>V: Audio
    V->>O: Audio
```

Audio never passes through core, so a busy call cannot slow down chat.
