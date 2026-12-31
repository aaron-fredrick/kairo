# Level 2: Containers

A "container" in C4 is an application or a data store, whether or not it runs in Docker.

## Now

A small server is only **core**, a database and a folder. The gateway, the worker and Redis are for growing.

```mermaid
flowchart TB
    member["<b>Member</b><br/>[Person]"]

    subgraph kairo["Kairo [Software system]"]
        web["<b>web</b><br/>[Svelte, in the browser]<br/>The interface"]
        core["<b>core</b><br/>[Python, FastAPI]<br/>Accounts, roles, channels, messages,<br/>files, previews"]
        gateway["<b>gateway</b><br/>[Rust, optional]<br/>Live connections, presence"]
        worker["<b>worker</b><br/>[Python, optional]<br/>Previews"]
        db[("<b>Database</b><br/>[SQLite or PostgreSQL]")]
        files[("<b>File storage</b><br/>[Folder, NAS or S3]")]
        redis[("<b>Redis</b><br/>[With the gateway, the worker or several cores]<br/>Events, presence, jobs")]
    end

    member -->|"Uses"| web
    web -->|"Requests<br/>[HTTPS, JSON]"| core
    web <-->|"Live events<br/>[WebSocket]"| gateway
    web <-.->|"Live events without a gateway<br/>[WebSocket]"| core
    gateway -->|"Checks access, passes on messages<br/>[HTTP, internal]"| core
    gateway <-->|"Events, presence"| redis
    core -->|"Reads and writes<br/>[SQL]"| db
    core -->|"Reads and writes"| files
    core <-->|"Events, presence, jobs"| redis
    worker -->|"Takes jobs"| redis
    worker -->|"Reads and writes"| files
    worker -->|"Reports results<br/>[HTTP, internal]"| core

    classDef person fill:#1e3a5f,stroke:#3b82f6,color:#dbeafe
    classDef system fill:#14532d,stroke:#22c55e,color:#dcfce7
    classDef store fill:#3b2f1e,stroke:#d97706,color:#fef3c7
    classDef external fill:#292524,stroke:#a8a29e,color:#e7e5e4
    classDef planned fill:#1f2937,stroke:#9ca3af,color:#e5e7eb,stroke-dasharray:6 4
    class member person
    class web,core,gateway,worker system
    class db,files,redis store
```

## Target: after phase 5

```mermaid
flowchart TB
    member["<b>Member</b><br/>[Person]"]

    subgraph kairo["Kairo [Software system]"]
        web["<b>web</b><br/>[Svelte]"]
        client["<b>client</b><br/>[Rust, Tauri]<br/>Windows, macOS, Linux, Android"]
        proxy["<b>Reverse proxy</b><br/>[Any: Caddy, Nginx, Traefik]<br/>One address, HTTPS"]
        core["<b>core</b><br/>[Python, FastAPI]<br/>All rules and all data"]
        gateway["<b>gateway</b><br/>[Rust]<br/>Live connections, presence"]
        worker["<b>worker</b><br/>[Python]<br/>Previews, push"]
        voice["<b>voice</b><br/>[LiveKit]<br/>Carries call audio"]
        redis[("<b>Redis</b><br/>Events, presence, jobs")]
        db[("<b>Database</b><br/>[PostgreSQL]")]
        files[("<b>File storage</b><br/>[S3-compatible]")]
    end

    member --> web
    member --> client
    web --> proxy
    client --> proxy
    proxy -->|"/api, /auth<br/>[HTTP]"| core
    proxy <-->|"/ws<br/>[WebSocket]"| gateway
    web <-->|"Audio<br/>[WebRTC]"| voice
    client <-->|"Audio<br/>[WebRTC]"| voice
    gateway -->|"Checks access, passes on messages<br/>[HTTP, internal]"| core
    gateway <-->|"Events"| redis
    core -->|"Events, jobs"| redis
    core -->|"SQL"| db
    core --> files
    worker -->|"Takes jobs"| redis
    worker --> files
    worker -->|"Reports results<br/>[HTTP, internal]"| core

    classDef person fill:#1e3a5f,stroke:#3b82f6,color:#dbeafe
    classDef system fill:#14532d,stroke:#22c55e,color:#dcfce7
    classDef store fill:#3b2f1e,stroke:#d97706,color:#fef3c7
    classDef external fill:#292524,stroke:#a8a29e,color:#e7e5e4
    classDef planned fill:#1f2937,stroke:#9ca3af,color:#e5e7eb,stroke-dasharray:6 4
    class member person
    class web,core,gateway,worker system
    class db,files,redis store
    class client,voice planned
    class proxy external
```

Dashed: planned. Only core reaches the database. Core, the gateway and the worker can each run as
several copies. All three can send traces and metrics to a monitoring system, which is left out here;
see [Telemetry](../telemetry.md).
