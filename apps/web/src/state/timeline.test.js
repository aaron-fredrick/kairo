import { describe, expect, it } from 'vitest';
import { PAGE, Timeline } from './timeline.svelte.js';

const message = (id, changes = {}) => ({
  id,
  room_id: 1,
  content: `message ${id}`,
  nonce: `n${id}`,
  sender: { id: 1 },
  attachments: [],
  reactions: [],
  ...changes,
});
const range = (from, to) => Array.from({ length: to - from + 1 }, (_, i) => message(from + i));

/** A server with a changeable history, which answers like the real one. */
function createServer(history) {
  const server = { history, beforeAnswer: () => {} };
  server.fetch = async ({ before = Infinity, after, limit }) => {
    const found = server.history.filter(({ id }) => id < before && id > (after ?? 0));
    const page = after === undefined ? found.slice(-limit) : found.slice(0, limit);
    await server.beforeAnswer();
    return page;
  };
  return server;
}

const ids = (timeline) => timeline.messages.map(({ id }) => id);

describe('Timeline', () => {
  it('loads the latest page, then older ones', async () => {
    const timeline = new Timeline(createServer(range(1, PAGE + 20)).fetch);
    await timeline.loadLatest();
    expect([ids(timeline)[0], timeline.hasOlder]).toEqual([21, true]);
    await timeline.loadOlder();
    expect([ids(timeline).length, timeline.hasOlder]).toEqual([PAGE + 20, false]);
  });

  it('shows a message once, however often it arrives', async () => {
    const timeline = new Timeline(createServer(range(1, 3)).fetch);
    await timeline.loadLatest();
    timeline.add(message(3));
    timeline.add(message(5));
    timeline.add(message(4));
    expect(ids(timeline)).toEqual([1, 2, 3, 4, 5]);
  });

  it('keeps a message that arrives while the first page is on its way', async () => {
    const server = createServer(range(1, 3));
    const timeline = new Timeline(server.fetch);
    server.beforeAnswer = () => timeline.add(message(4));
    await timeline.loadLatest();
    expect(ids(timeline)).toEqual([1, 2, 3, 4]);
  });

  it('catches up with edits and deletions missed while offline', async () => {
    const server = createServer(range(1, 5));
    const timeline = new Timeline(server.fetch);
    await timeline.loadLatest();
    server.history = [message(1), message(2, { content: 'edited' }), message(4), message(6)];
    await timeline.loadLatest();
    expect(ids(timeline)).toEqual([1, 2, 4, 6]);
    expect(timeline.messages[1].content).toBe('edited');
  });

  it('keeps older pages only if nothing is missing in between', async () => {
    const server = createServer(range(1, PAGE + 50));
    const timeline = new Timeline(server.fetch);
    await timeline.loadLatest();
    await timeline.loadOlder();
    server.history = range(1, PAGE + 60);
    await timeline.loadLatest();
    expect(ids(timeline)[0]).toBe(1);
    server.history = range(1, 1000);
    await timeline.loadLatest();
    expect(ids(timeline)[0]).toBe(1001 - PAGE);
    expect(timeline.hasOlder).toBe(true);
  });

  it('does not bring back a message deleted while its page was on its way', async () => {
    const server = createServer(range(1, 3));
    const timeline = new Timeline(server.fetch);
    server.beforeAnswer = () => {
      server.beforeAnswer = () => {};
      server.history = [message(1), message(3)];
      timeline.remove(2);
    };
    await timeline.loadLatest();
    expect(ids(timeline)).toEqual([1, 3]);
  });

  it('shows an old message with what surrounds it, and finds the way back', async () => {
    const server = createServer(range(1, 500));
    const timeline = new Timeline(server.fetch);
    await timeline.loadLatest();
    await timeline.loadAround(200);
    expect(ids(timeline)).toContain(200);
    expect(timeline.isAtPresent).toBe(false);
    timeline.add(message(501));
    expect(ids(timeline)).not.toContain(501);
    server.history.push(message(501));
    while (!timeline.isAtPresent) await timeline.loadNewer();
    expect(ids(timeline)).toEqual(range(ids(timeline)[0], 501).map(({ id }) => id));
  });

  it('stays usable when loading fails', async () => {
    const timeline = new Timeline(async () => {
      throw new Error('offline');
    });
    await expect(timeline.loadLatest()).rejects.toThrow('offline');
    expect([timeline.problem, timeline.isLoading]).toEqual(['offline', false]);
  });

  it('confirms or refuses what is being sent', async () => {
    const timeline = new Timeline(createServer([]).fetch);
    timeline.addPending({ nonce: 'n1' });
    timeline.addPending({ nonce: 'n2' });
    timeline.refuse('n2', 'Too long');
    timeline.add(message(1));
    expect(timeline.pending).toEqual([{ nonce: 'n2', problem: 'Too long' }]);
    timeline.discard('n2');
    expect(timeline.pending).toEqual([]);
  });

  it('counts a reaction once per person', () => {
    const timeline = new Timeline(createServer([]).fetch);
    timeline.add(message(1));
    const react = (userId, isAdded) =>
      timeline.setReaction({ message_id: 1, emoji: '👍', user_id: userId, is_added: isAdded });
    react(1, true);
    react(1, true);
    react(2, true);
    expect(timeline.messages[0].reactions).toEqual([{ emoji: '👍', user_ids: [1, 2] }]);
    react(1, false);
    react(2, false);
    expect(timeline.messages[0].reactions).toEqual([]);
  });
});
