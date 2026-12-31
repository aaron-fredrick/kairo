# Architecture

Kairo is a chat server that friends host themselves, on one computer or on several.

## Applications

An application is something you start, copy and update on its own.

| Application | Responsible for | Not responsible for | Built with | Status |
| --- | --- | --- | --- | --- |
| **core** | Accounts, roles, channels, messages, files. The only application that uses the database. | Holding many live connections, on servers that run the gateway | Python, FastAPI | Works |
| **web** | The interface in the browser | Any rule that matters for security | Svelte | Works |
| **gateway** | Live connections, delivering events, who is online | Saving anything; deciding who may see what | Rust | Works; only needed to grow |
| **worker** | Slow jobs: previews now, push notifications later | Using the database; it reports results to core | Python, in the same package as core | Works; only needed to grow |
| **voice** | Carrying audio between people in a call | Deciding who may join; core signs the ticket | LiveKit, unmodified | Phase 5, optional |
| **client** | The desktop and Android app | Its own copy of the interface; it shares the web app's | Rust, Tauri | Phase 5 |

## Modules inside core

Core is one application with clear internal walls. That keeps a small server simple, and leaves
the option of moving a module out later if it ever needs to grow separately.

| Module | Responsible for | Owns these tables |
| --- | --- | --- |
| `auth` | Who someone is: guests, accounts, passwords, sessions, limits on attempts | `users`, `sessions` |
| `guild` | Channels, roles, invites and settings; who may see and do what | `server_settings`, `roles`, `member_roles`, `categories`, `rooms`, `room_roles`, `invites` |
| `message` | Channel and direct messages, reactions, unread marks, search | `messages`, `reactions`, `read_states`, `direct_messages` |
| `media` | Files, previews, avatars | `uploads`, `staged_uploads`, `attachments` |
| `audit` | The log of who did what, and deleting it after a while | `audit_entries` |
| `admin` | The dashboard; gathers what the other modules know | none |
| `realtime` | Live connections and presence for servers without the gateway, and what the gateway asks core | none |
| `voice` *(phase 5)* | Who may join a call, and the tickets for it | none |
| `notification` *(phase 4)* | Who should be notified of what | to be decided |

## Rules

1. **Each table has one owner.** Other modules call the owner's functions; they never query its tables.
2. **One place decides who may see a channel:** `GuildService`. History, search, files and live
   connections all ask it, so no route can forget a check of its own. A channel is called a *room*
   in the code and the API.
3. **Save first, then broadcast.** An event can get lost; the database cannot. After reconnecting,
   a client asks for everything after the last message it has, and sends again what was not
   confirmed. The [event protocol](protocol.md) describes this.
4. **SQLite means exactly one copy of core.** Several copies need PostgreSQL and Redis. With
   `KAIRO_MODE=cluster`, core refuses to start without them.
5. **No built-in secrets.** Core does not start without a signing secret and an admin password.
6. **Every address is configurable.** Any database, Redis or S3-compatible storage can be used,
   whether Kairo's setup started it or not.
7. **All services share one file storage:** a folder, which may be on a NAS, or S3. Core marks it with
   an ID, and a service that finds another one refuses to work.
8. **Every service reports in the same way,** with one trace ID for one action, and never with
   anything private. See [Telemetry](telemetry.md).

## Where things are

```text
apps/core/kairo_core/
  config.py         settings, and the checks on them
  app.py            puts the application together
  container.py      builds what lives as long as the process
  worker.py         the separate worker, `python -m kairo_core worker`
  dependencies.py   what routes can ask for, including the signed-in user
  infra/            database, events, file storage
  observability/    logs, traces, metrics
  modules/<name>/   models, service (the rules), router (HTTP only), schemas
apps/core/migrations/   the only database history
apps/gateway/src/       main (routes), connection, events, presence, core_client, config,
                        telemetry
apps/web/               the browser interface
deploy/                 prepared setups: Solo, Standard, Swarm, monitoring
dev/                    runs and tests the services together
```
