# Level 3: Components of core

```mermaid
flowchart TB
    web["<b>web</b><br/>[Svelte]"]
    gateway["<b>gateway</b><br/>[Rust, optional]"]

    subgraph core["core [Python, FastAPI]"]
        routes["<b>Routers</b><br/>HTTP only: read the request,<br/>call a service, shape the answer"]
        internal["<b>Internal API</b><br/>What the gateway may ask.<br/>Off without INTERNAL_SECRET"]
        realtime["<b>realtime</b><br/>Live connections, presence"]
        message["<b>message</b><br/>Messages, reactions, unread marks,<br/>search"]
        media["<b>media</b><br/>Files, avatars, previews"]
        guild["<b>guild</b><br/>Channels, roles, invites, settings;<br/>who may see and do what"]
        admin["<b>admin</b><br/>The dashboard: gathers what<br/>the others know"]
        audit["<b>audit</b><br/>Who did what, for a while"]
        auth["<b>auth</b><br/>Accounts, passwords, sessions,<br/>limits on attempts"]
        thumbs["<b>Thumbnail worker</b><br/>Background task"]
        events["<b>Event bus</b><br/>In-process or Redis"]
        storage["<b>File storage</b><br/>Local folder or S3"]
        database["<b>Database</b><br/>Connections, migrations"]
    end

    web -->|"HTTPS"| routes
    web <-->|"WebSocket"| realtime

    gateway -->|"HTTP, with a secret"| internal

    routes --> admin & message & media & guild & auth
    admin --> message & media & guild & auth & audit
    message & guild & auth -->|"Record actions"| audit
    internal --> message & guild & auth
    realtime -->|"Sends messages"| message
    realtime -->|"Checks the session"| auth
    realtime -->|"Which channels are visible?"| guild
    realtime <-->|"Subscribes, announces"| events

    message -->|"Checks access and permissions"| guild
    message -->|"Attaches files"| media
    message -->|"Looks up senders"| auth
    message -->|"Announces changes"| events
    guild -->|"Announces changes"| events
    message -->|"Queues previews"| thumbs
    thumbs -->|"Renders"| media
    thumbs -->|"Announces previews"| events

    media --> storage
    auth & guild & message & media & audit --> database

    classDef person fill:#1e3a5f,stroke:#3b82f6,color:#dbeafe
    classDef system fill:#14532d,stroke:#22c55e,color:#dcfce7
    classDef store fill:#3b2f1e,stroke:#d97706,color:#fef3c7
    classDef external fill:#292524,stroke:#a8a29e,color:#e7e5e4
    classDef planned fill:#1f2937,stroke:#9ca3af,color:#e5e7eb,stroke-dasharray:6 4
    class web,gateway external
    class routes,internal,realtime,message,media,guild,auth,admin,audit,thumbs system
    class events,storage,database store
```

Dependencies point one way: `admin` and `realtime` → `message` → `media`, `guild` → `auth` → `audit`. A
module never calls one that depends on it. Every file request passes through `message`, because only the message
tells which channel, and so which people, a file belongs to.
