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
| Files in a folder or in S3, and the services check that it is the same one | A NAS is what many people have at home. One that is not mounted looks like an empty folder, and files would silently go to the wrong disk. | Requiring S3 as soon as there are several copies |
| OpenTelemetry's formats and variables everywhere, sent directly to any receiver | One trace ID follows an action through every service, and people can use the tools they have | A format of our own, or `/metrics` pages that must be hidden from the internet |
| Our own code for the spans of requests in core | FastAPI's built-in telemetry records whole addresses, with search texts and invite codes in them | Turning it on and removing those later |
| The activity log is a table that core writes together with the action | It cannot miss anything, and administrators read it in the app without access to the server | Finding it in the log files |
| The activity log has no messages, addresses or unknown sign-in names, and is deleted after 90 days | Administrators need to know what happened to the server, not what friends say to each other. A mistyped name can be a password. | Recording everything |
| Quick tests for every push, everything else for pull requests | Someone working on a branch gets an answer in minutes, and nothing is merged without the slow tests | Running every test every time |
| SeaweedFS as storage in the Swarm setup | The MinIO image could not be downloaded anonymously when we checked. Compose setups use a local folder. | MinIO |
| LiveKit for voice | Relaying audio through home routers and firewalls is hard, and already solved there | Writing our own media server |
| SQLite or PostgreSQL, one migration history | One computer should need no database setup, and moving up should not mean another schema | PostgreSQL only |
| The `register` service is dropped | Docker, Kubernetes and proxies already know which copies are healthy | Maintaining our own service registry |
| The worker is core's package with another command | It shares the code for files and previews, and one image is less to build and update | A service with its own copy of that code |
| The worker asks core over HTTP and takes jobs from Redis | Core stays the only application that uses the database. A job lost in Redis is found again, because core regularly looks for files without previews. | Workers that write to the database |
| Messages are saved at once, by core | A message in a queue is lost if the queue is, and could not be shown to be saved | A worker that writes messages to the database later |
| Core deletes unused files itself, every hour | It is a short database query and a few deletions, so another service would only add work | A clean-up worker |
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
| Does background voice work reliably on Android? | Build a small test app before anything else in phase 5 | Phase 5 |
