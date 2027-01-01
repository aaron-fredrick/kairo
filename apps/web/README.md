# Kairo web

The interface in the browser, made with [Svelte](https://svelte.dev/). Core serves the finished files.
[Interface design](../../docs/design/README.md) explains how it looks and behaves, and why.

## Run it

You need Node.js 22, and [core](../core/README.md) running on port 8000. In this folder:

```shell
npm ci
npm run dev
```

Vite prints the address. It passes everything for the server on to core; set `KAIRO_CORE_URL` if core
runs elsewhere. `npm run build` writes the finished app to `dist`.

## Where things are

| Folder in `src` | Holds |
| --- | --- |
| `state/` | What the app knows and does. `chat.svelte.js` is the centre: components read from it and call it. `timeline.svelte.js` keeps the messages of one channel. |
| `lib/` | Talking to the server, and formatting text and times. Nothing here knows about components. |
| `chat/` | The channel list, messages and the field to write in |
| `dialogs/` | Everything that opens on top: account, invites, settings, dashboard |
| `ui/` | Building blocks without knowledge of chat, such as menus and icons |

A message goes from `Composer` to `chat.sendMessage`, over the live connection in
`lib/connection.js`, and is shown as waiting until the server confirms it. The
[event protocol](../../docs/architecture/protocol.md) describes the events.

## Work on it

```shell
npm run lint
npm run check
npm test
```

`check` looks for type errors. [Testing](../../docs/testing.md) explains the kinds of tests.
