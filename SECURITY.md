# Security

## Report a problem

Please do not open a public issue for something that could be used against people's servers. Use
[Report a vulnerability](https://github.com/aaron-fredrick/kairo/security/advisories/new) instead:
only the maintainers can read it. You need a GitHub account.

Say what someone could do, how to reproduce it, and which version or commit you used. Kairo is
maintained by volunteers, so an answer can take a few days. Once a fix is released, we publish an
advisory, and name you in it if you like.

## Which version gets fixes

Only the newest one: the `latest` images, built from `main`. [Update](deploy/README.md#update) says how
to get it.

## Running a server safely

- Use HTTPS when people connect over the internet. Without it, others on the way can read messages
  and take over sessions.
- Make the server invite-only in its settings before it is reachable from outside.
- Keep the `.env` file and your [backups](deploy/backup.md) private. They hold the secrets and all
  messages.
- Messages are not end-to-end encrypted. Whoever runs the server can read them.
