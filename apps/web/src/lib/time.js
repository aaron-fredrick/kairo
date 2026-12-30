const clock = new Intl.DateTimeFormat([], { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const day = new Intl.DateTimeFormat([], { weekday: 'long', day: 'numeric', month: 'long' });
const dayWithYear = new Intl.DateTimeFormat([], { day: 'numeric', month: 'long', year: 'numeric' });
const full = new Intl.DateTimeFormat([], { dateStyle: 'full', timeStyle: 'short' });
const short = new Intl.DateTimeFormat([], { dateStyle: 'medium', timeStyle: 'short' });

export const formatClock = (time) => clock.format(new Date(time));
export const formatFull = (time) => full.format(new Date(time));
export const formatShort = (time) => short.format(new Date(time));

export function formatDay(time, now = new Date()) {
  const date = new Date(time);
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (isSameDay(date, now)) return 'Today';
  if (isSameDay(date, yesterday)) return 'Yesterday';
  return (date.getFullYear() === now.getFullYear() ? day : dayWithYear).format(date);
}

export function isSameDay(first, second) {
  return new Date(first).toDateString() === new Date(second).toDateString();
}
