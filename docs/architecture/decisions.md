# Decisions

## Made

| Decision | Because | Instead of |
| --- | --- | --- |
| One core application with modules | Auth, rooms and messages change together and share transactions. Splitting them would add network failures without helping a server for friends. | A service each for auth, guild, message and media |
| A separate gateway | Live connections grow with the number of people online, everything else with activity. They need to be copied independently. | Core holding all connections |
| Rust for the gateway and the client | Many idle connections in little memory, and one language for both | Python, Go |
| Small servers do not run the gateway | Core keeps its own realtime module, so one process and no Redis are enough. The same tests check both, so they cannot drift apart. | Requiring Redis and a second process everywhere |
| The sender picks a nonce, and core saves each nonce once | A client can send again whenever it is unsure, which is what makes a crash in the middle of sending harmless | Hoping that the first attempt arrived |
| The gateway asks core over HTTP | The rules stay in one place, and the gateway needs no access to the database or the signing secret | Checking tokens and rooms in the gateway |
| LiveKit for voice | Relaying audio through home routers and firewalls is hard, and already solved there | Writing our own media server |
| SQLite or PostgreSQL, one migration history | One computer should need no database setup, and moving up should not mean another schema | PostgreSQL only |
| The `register` service is dropped | Docker, Kubernetes and proxies already know which copies are healthy | Maintaining our own service registry |
| Sessions are stored, and refresh tokens work once | Signing out takes effect immediately, and a stolen refresh token stops working after use | Tokens that stay valid until they expire |
| One installation is one server | A group has one place, and hosting a second one is cheap. Accounts, roles and limits stay simple. | Many servers in one installation, as Discord has |
| Permissions come from roles, and visibility from the channel | Two questions with one answer each: "may this person do it?" and "may they see it?" | Exceptions for each permission in each channel |
| Nobody can act on people or roles at their own rank or above, or give away what they lack | A moderator's account that was taken over cannot take over the server | Trusting everyone who may manage roles |
| One live connection for each app, carrying all channels | Unread marks need events from every channel, and one connection is easier to keep alive | A connection for each channel |
| "Something changed, load it again" for channels, roles and members | It cannot get out of step, and these change rarely | An event for every kind of change |
| Invite codes are behind the `#` in the link | Browsers do not send that part, so codes stay out of proxy logs | A code in the path |
| Every guest gets a new account | Reusing a guest name handed its private messages to the next person | A pool of reused names |

## Known limits

- **Banning a guest does not keep the person out**, because anyone can come back as a new guest. Turn
  guests off or make the server invite-only.
- **Direct messages exist in the API only**, not yet in the interface.

## Open

| Question | Leaning towards | Needed by |
| --- | --- | --- |
| Which storage server do the prepared setups include? | SeaweedFS, because the MinIO image could not be downloaded anonymously when we checked. Local files stay the default. | Phase 4 |
| Does background voice work reliably on Android? | Build a small test app before anything else in phase 5 | Phase 5 |
