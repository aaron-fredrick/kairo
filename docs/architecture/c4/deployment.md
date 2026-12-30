# Deployment diagrams

Four ways to host Kairo. The files for the first three are in [deploy](../../../deploy/README.md); Kubernetes
follows in [phase 4](../../plan/README.md#phase-4-hosting).

| Setup | For | Copies of core | Gateway, worker and Redis | Database | Files |
| --- | --- | --- | --- | --- | --- |
| **Solo** | One computer, a group of friends | 1 | None | SQLite | Local folder |
| **Standard** | One server with Docker Compose | 1 | Yes | PostgreSQL | Folder or NAS |
| **Cluster** | Several servers: Swarm or Kubernetes | 2 or more | Yes | PostgreSQL | S3 or NAS |
| **Bring your own** | You already run a database, Redis or storage | Any | Yours | Yours | Yours |

## Solo

```mermaid
flowchart LR
    friends["<b>Friends</b><br/>[Browser or client]"]
    subgraph machine["One computer [Windows, macOS or Linux]"]
        core["<b>core</b><br/>[1 process, port 8000]<br/>Also serves the web app"]
        data[("<b>data folder</b><br/>SQLite file and uploads")]
    end
    friends -->|"HTTP and WebSocket"| core
    core --> data

    classDef person fill:#1e3a5f,stroke:#3b82f6,color:#dbeafe
    classDef system fill:#14532d,stroke:#22c55e,color:#dcfce7
    classDef store fill:#3b2f1e,stroke:#d97706,color:#fef3c7
    classDef external fill:#292524,stroke:#a8a29e,color:#e7e5e4
    classDef planned fill:#1f2937,stroke:#9ca3af,color:#e5e7eb,stroke-dasharray:6 4
    class friends person
    class core system
    class data store
```

One process and one folder: backing up that folder backs up the server.

## Cluster

```mermaid
flowchart TB
    friends["<b>Friends</b><br/>[Browser or client]"]
    subgraph cluster["Swarm or Kubernetes"]
        proxy["<b>Reverse proxy or ingress</b><br/>HTTPS, load balancing"]
        subgraph stateless["Can be copied"]
            web["<b>web</b> x N"]
            core["<b>core</b> x N"]
            gateway["<b>gateway</b> x N"]
            worker["<b>worker</b> x N"]
        end
        migrate["<b>migration job</b><br/>Runs once per update, before core"]
        voice["<b>voice</b><br/>[LiveKit]<br/>Optional, needs its own UDP ports"]
    end
    subgraph data["Data services: in the cluster or your own"]
        db[("<b>PostgreSQL</b>")]
        redis[("<b>Redis</b>")]
        files[("<b>S3-compatible storage or NAS</b>")]
    end

    friends --> proxy
    friends <-->|"Audio [UDP]"| voice
    proxy --> web & core & gateway
    core --> db & redis & files
    gateway --> redis & core
    worker --> redis & files & core
    migrate --> db

    classDef person fill:#1e3a5f,stroke:#3b82f6,color:#dbeafe
    classDef system fill:#14532d,stroke:#22c55e,color:#dcfce7
    classDef store fill:#3b2f1e,stroke:#d97706,color:#fef3c7
    classDef external fill:#292524,stroke:#a8a29e,color:#e7e5e4
    classDef planned fill:#1f2937,stroke:#9ca3af,color:#e5e7eb,stroke-dasharray:6 4
    class friends person
    class web,core,gateway,worker system
    class db,redis,files store
    class voice planned
    class proxy,migrate external
```

Load balancers should send traffic only to copies whose `/health/ready` answers 200. Sticky sessions
are not needed: any copy can serve any request or connection.
