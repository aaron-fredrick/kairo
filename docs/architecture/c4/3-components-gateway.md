# Level 3: Components of the gateway

```mermaid
flowchart TB
    web["<b>web</b><br/>[Svelte]"]

    subgraph gateway["gateway [Rust, axum]"]
        routes["<b>Routes</b> (main.rs)<br/>Accepts connections, health checks,<br/>orderly stop"]
        connection["<b>Connection</b><br/>One per open connection:<br/>all channels of one person,<br/>rechecks access"]
        hub["<b>Event hub</b> (events.rs)<br/>One Redis subscription per channel,<br/>however many connections listen"]
        presence["<b>Presence</b><br/>Entries that expire after 90 s"]
        client["<b>Core client</b><br/>The only way to core"]
    end

    core["<b>core</b><br/>[Python, FastAPI]"]
    redis[("<b>Redis</b>")]

    web <-->|"WebSocket"| routes
    routes -->|"Who is this, and what may they see?"| client
    routes -->|"Opens, then accepts"| connection
    connection -->|"Subscribes to visible channels"| hub
    hub -->|"Events"| connection
    connection -->|"Messages, rechecks"| client
    connection -->|"Renews, removes"| presence
    connection -->|"Announces who is online, and typing"| redis
    client -->|"HTTP, with a secret"| core
    hub <-->|"Subscriptions"| redis
    presence --> redis

    classDef person fill:#1e3a5f,stroke:#3b82f6,color:#dbeafe
    classDef system fill:#14532d,stroke:#22c55e,color:#dcfce7
    classDef store fill:#3b2f1e,stroke:#d97706,color:#fef3c7
    classDef external fill:#292524,stroke:#a8a29e,color:#e7e5e4
    classDef planned fill:#1f2937,stroke:#9ca3af,color:#e5e7eb,stroke-dasharray:6 4
    class web,core external
    class routes,connection,hub,presence,client system
    class redis store
```

- A connection that falls more than 256 events behind is closed. Skipping some would leave a gap
  nobody notices; after reconnecting, the client fetches what it missed.
- Every message and every request to core belongs to a trace, which core continues
  (telemetry.rs, left out above because every part uses it).
- When Redis is lost, every connection is closed for the same reason.
- When core is away, connections stay open. Messages are answered with `retry: true`, and clients
  send them again.
