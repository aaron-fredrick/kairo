# Level 1: Context

Who uses Kairo, and what it depends on.

```mermaid
flowchart TB
    member["<b>Member</b><br/>[Person]<br/>Chats, shares files, joins calls"]
    staff["<b>Admin or moderator</b><br/>[Person]<br/>Manages channels, roles and members"]
    host["<b>Host</b><br/>[Person]<br/>Runs the server"]

    kairo["<b>Kairo</b><br/>[Software system]<br/>Text and voice chat for a group of friends,<br/>over a home network or the internet"]

    push["<b>Push services</b><br/>[External system]<br/>Wake up phones - phase 4, optional"]
    monitoring["<b>Monitoring</b><br/>[External system]<br/>Anything that receives OpenTelemetry,<br/>optional"]

    member -->|"Uses<br/>[HTTPS, WebSocket, WebRTC]"| kairo
    staff -->|"Manages<br/>[HTTPS]"| kairo
    host -->|"Installs, configures, updates"| kairo
    kairo -.->|"Sends notifications<br/>[HTTPS]"| push
    kairo -->|"Sends traces and metrics<br/>[OTLP over HTTP]"| monitoring

    classDef person fill:#1e3a5f,stroke:#3b82f6,color:#dbeafe
    classDef system fill:#14532d,stroke:#22c55e,color:#dcfce7
    classDef store fill:#3b2f1e,stroke:#d97706,color:#fef3c7
    classDef external fill:#292524,stroke:#a8a29e,color:#e7e5e4
    classDef planned fill:#1f2937,stroke:#9ca3af,color:#e5e7eb,stroke-dasharray:6 4
    class member,staff,host person
    class kairo system
    class monitoring external
    class push planned
```

Dashed: planned. Kairo needs nothing from the internet for text chat on a home network.
