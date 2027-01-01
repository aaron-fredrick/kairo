# Plan

**Goal:** a chat server with text and voice that friends can host themselves, over a home network or
the internet. Easy to start on one computer, and able to grow to several without starting over. It
does not try to match Discord feature for feature.

How the parts fit together is in [Architecture](../architecture/README.md).

## Phases

| Phase | Result | Status |
| --- | --- | --- |
| [1. Foundation](#phase-1-foundation) | A core that starts, is tested, and does not leak private data | Done |
| [2. Gateway](#phase-2-gateway) | Live connections in their own application | Done |
| [3. Servers and interface](#phase-3-servers-and-interface) | Channels, roles, invites and a proper interface | Built and tested; not yet used by a real group |
| [4. Hosting](#phase-4-hosting) | Prepared setups and guides for every way to host | Started |
| [5. Client and voice](#phase-5-client-and-voice) | Desktop and Android app, with calls | Planned |

A phase is finished when everything under "Done when" is true, not when its code is written.

### Phase 1: Foundation

- [x] Clean up: understand every branch and decide what continues
- [x] One core application with separate modules
- [x] One migration history, also for databases made by earlier versions
- [x] Carry over main's features: guests, staff, rooms, messages, files, avatars, presence
- [x] A test for every problem found in the old code (below)
- [x] CI that tests what is in the repository, and a container image
- [x] Tests sorted into [levels](../testing.md), up to browsers using an installed Kairo
- [x] Remove the folders of the previous design

Problems in the old code that this phase removes:

| Problem | Now |
| --- | --- |
| Guests could read the history of the admin room | One place decides room access, and everything asks it |
| A reused guest name came with the previous guest's private messages | Every guest gets a new account |
| A crafted upload ID could read files from the server's data folder, and delete them | Upload IDs are looked up in the database and belong to their uploader |
| Any signed-in user could open any file by its number | A file is as private as the room it was posted in |
| Messages arrived several times after a room had been empty | Subscriptions end when the last connection leaves |
| Refresh tokens also worked as access tokens | The two are different kinds of token |
| The access token was written to the server log for every live connection | Tokens are hidden in logs |
| The health check always said "connected" | It checks each dependency, and answers 503 when one fails |
| The signing secret and admin password had defaults | Core does not start without them |

**Done when** a fresh checkout starts with the few commands in the README, all tests pass in CI, and the existing web
app works against core.

### Phase 2: Gateway

- [x] Write down the [event protocol](../architecture/protocol.md): names, fields, versions, errors
- [x] Protocol tests that both core's realtime module and the gateway must pass
- [x] Gateway in Rust: connect, check access with core, deliver, presence
- [x] Decide whether solo servers run it: [they do not](../architecture/decisions.md#made)
- [x] Reconnect, send again and catch up in the web app without reloading
- [x] One command that runs everything locally, without Docker ([dev](../../dev/README.md))
- [x] Load test with several copies
- [x] The same tests in CI with a real Redis, and a container image

**Done when** any copy of the gateway or core can be stopped during a chat without losing a message.

### Phase 3: Servers and interface

- [x] Channels in categories, roles with permissions, invites, kicking and banning
- [x] Registered accounts next to guests; limits on repeated sign-in attempts
- [x] Edit, delete and react to messages; typing indicators; unread markers; search
- [x] Interface rebuilt on [shared design rules](../design/README.md), usable by keyboard and on a phone
- [x] One live connection for all channels
- [x] Dashboard for administrators: who is online, the server at a glance, who did what
- [ ] Try it with a real group, on real phones
- [ ] Direct messages in the interface: they exist in the API

**Done when** a group can use it as its everyday chat without the host touching the database.

### Phase 4: Hosting

- [x] Compose files for Solo and Standard, and a Swarm stack, tested on three servers
      ([deploy](../../deploy/README.md))
- [ ] Kubernetes manifests
- [ ] Installation without containers on Windows, macOS and Linux
- [x] Separate worker for previews, in any number of copies
- [x] One standard for [logs, traces and metrics](../architecture/telemetry.md) in every service
- [x] Optional monitoring with Prometheus, Jaeger and Grafana
- [x] Files in a local folder, on a NAS or in S3, with a check that all services use the same
- [ ] Push notifications
- [x] Guide for [backup and restore](../../deploy/backup.md), tested in CI
- [ ] Guides: load balancing, HTTPS, access from the internet, your own PostgreSQL, Redis or
      storage, moving from Solo to Standard
- [x] Published images for x86
- [ ] Published images for ARM

**Done when** every setup has been installed from its guide on a clean machine.

### Phase 5: Client and voice

- [ ] First, a small test app: a call on Android that continues with the screen off
- [ ] Voice module in core, with LiveKit as an optional part of each setup
- [ ] Client for Windows, macOS, Linux and Android: choose a server, pick files, notifications
- [ ] Calls: join, leave, mute, push-to-talk, choose devices

**Done when** people on a home network and people outside it can talk in the same call.

## How we work

- Each phase gets its own branch and pull request into `dev`; `main` holds what is released.
- A fixed problem comes with a test that fails without the fix.
- Decisions go into [decisions.md](../architecture/decisions.md) with their reason, in the same pull
  request.
- [CONTRIBUTING.md](../../CONTRIBUTING.md) describes the branches and the checks a change must pass.
- Tick items off here in the pull request that finishes them.
