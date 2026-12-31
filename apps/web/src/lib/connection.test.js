// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { LiveConnection } from './connection.js';

class FakeSocket {
  static OPEN = 1;
  /** @type {FakeSocket[]} */
  static all = [];
  /** @type {() => void} */
  onopen;
  /** @type {() => void} */
  onclose;

  constructor(url) {
    this.url = url;
    this.readyState = 0;
    this.sent = [];
    FakeSocket.all.push(this);
  }

  open() {
    this.readyState = FakeSocket.OPEN;
    this.onopen();
  }

  send(text) {
    this.sent.push(JSON.parse(text));
  }

  close() {
    this.readyState = 3;
  }
}

let connection;
let handlers;

beforeEach(async () => {
  vi.useFakeTimers();
  vi.stubGlobal('WebSocket', FakeSocket);
  FakeSocket.all = [];
  handlers = {
    getUrl: vi.fn(async () => 'ws://kairo/ws'),
    onOpen: vi.fn(),
    onEvent: vi.fn(),
    onStatus: vi.fn(),
  };
  connection = new LiveConnection(handlers);
  await vi.advanceTimersByTimeAsync(0);
});

afterEach(() => {
  connection.close();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('sends only while connected', () => {
  const [socket] = FakeSocket.all;
  expect(connection.send({ event: 'typing' })).toBe(false);
  socket.open();
  expect(connection.send({ event: 'typing' })).toBe(true);
  expect(socket.sent).toEqual([{ event: 'typing' }]);
});

it('reconnects after losing the connection', async () => {
  FakeSocket.all[0].open();
  FakeSocket.all[0].onclose();
  expect(handlers.onStatus).toHaveBeenLastCalledWith('connecting');
  await vi.advanceTimersByTimeAsync(500);
  FakeSocket.all[1].open();
  expect(handlers.onOpen).toHaveBeenCalledTimes(2);
  expect(handlers.onStatus).toHaveBeenLastCalledWith('connected');
});

it('waits longer after every failure, but never more than 15 seconds', async () => {
  handlers.getUrl.mockRejectedValue(new Error('offline'));
  vi.spyOn(console, 'warn').mockImplementation(() => {});
  vi.spyOn(Math, 'random').mockReturnValue(1);
  FakeSocket.all[0].onclose();
  const attempts = [];
  handlers.getUrl.mockImplementation(async () => {
    attempts.push(Date.now());
    throw new Error('offline');
  });
  await vi.advanceTimersByTimeAsync(60_000);
  const pauses = attempts.slice(1).map((time, index) => time - attempts[index]);
  expect(pauses.slice(0, 5)).toEqual([1000, 2000, 4000, 8000, 15_000]);
  expect(Math.max(...pauses)).toBe(15_000);
});

it('gives up a connection that went silent', async () => {
  FakeSocket.all[0].open();
  await vi.advanceTimersByTimeAsync(20_000);
  expect(FakeSocket.all[0].sent).toEqual([{ event: 'ping' }]);
  await vi.advanceTimersByTimeAsync(41_000);
  expect(FakeSocket.all).toHaveLength(2);
});

it('stays closed once it was closed', async () => {
  FakeSocket.all[0].open();
  connection.close();
  await vi.advanceTimersByTimeAsync(60_000);
  expect(FakeSocket.all).toHaveLength(1);
});
