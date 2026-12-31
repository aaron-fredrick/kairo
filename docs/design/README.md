# Interface design

How the web app looks and behaves, and why. The values are in
[app.css](../../apps/web/src/app.css); this page has the reasons.

## Direction

A chat among friends is open for hours, often in the evening, next to a game or some work. It should
be easy to scan, quiet when nothing happens, and feel like the group's own place.

| Direction | For | Against |
| --- | --- | --- |
| Bubbles, as on a phone messenger | Familiar, good for two people | Wastes width, and hides who said what in a group |
| Compact lines, as in IRC | The most text on a screen | Pictures and reactions do not fit, hard to start with |
| **Time rail** (chosen) | Times line up on the left, so a glance shows when the conversation moved on; text stays readable | The rail costs 60 px on a phone |

## Rules

- **One accent.** Amber marks what needs attention or can be pressed: unread messages, the main
  button, the focus. Red is only for what cannot be undone.
- **Warm surfaces in two themes.** The system's setting chooses light or dark. Text has a contrast
  of at least 4.5:1 on every surface in both.
- **Lines and spacing separate things,** not boxes within boxes, shadows or gradients.
- **Icons are drawn in one style** in [Icon.svelte](../../apps/web/src/ui/Icon.svelte). Emoji belong to
  the people writing, not to the interface.
- **Motion explains a change** and takes 130 ms. It is off when the system asks for less motion.
- **Everything works by keyboard.** `Ctrl+K` searches, `↑` in an empty message field edits your last
  message, `Esc` closes what is open. The focus is always visible and returns to where it was.
- **On a touch screen,** buttons are at least 44 px high. Tapping a message shows what can be done
  with it.
- **Say what happened and what to do,** in plain words. A message that was not sent stays visible,
  with its reason.

## Log

| Choice | Reason |
| --- | --- |
| Channels left, members right, messages between | People who used other chat apps find their way at once |
| On a phone, channels and members slide over the messages | The conversation needs the full width |
| Message buttons appear on hover, focus or tap | Beside every message they were clutter, most of all on a phone |
| Settings are a dialog, not a page | The conversation stays where it was |
| The dashboard is a dialog with the same tabs | Administrators look at it for a moment, then go on chatting |
| Activity is written in sentences, on the time rail | "admin banned mia: spam" needs no explanation, and times line up as in a channel |
| Native dialogs, popovers and checkboxes | The browser already handles focus, `Esc` and screen readers |
| No component library or web font | Nothing extra to download over a home connection |
