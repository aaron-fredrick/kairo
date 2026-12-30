import { SvelteMap } from 'svelte/reactivity';
import {
  SessionEndedError,
  forgetSession,
  getAccessToken,
  hasSession,
  renewSession,
  request,
  send,
  signIn,
} from '../lib/api.js';
import { LiveConnection } from '../lib/connection.js';
import { Timeline } from './timeline.svelte.js';

// Well within the access token's 15 minutes, so images never load with an expired one.
const RENEWAL_INTERVAL_MS = 10 * 60 * 1000;
const RESEND_DELAY_MS = 2000;
const TYPING_INTERVAL_MS = 3000;
const MAX_REFRESHES = 3;
const LAST_ROOM_KEY = 'kairo_last_room';

/** Everything the interface shows and does. There is one, `chat`. */
class Chat {
  /** @type {'loading' | 'signed-out' | 'ready'} */
  phase = $state('loading');
  notice = $state(null);
  isConnected = $state(false);

  settings = $state.raw(null);
  me = $state.raw(null);
  permissions = $state.raw(new Set());
  roles = $state.raw([]);
  categories = $state.raw([]);
  rooms = $state.raw([]);
  /** Members and present guests, by ID. */
  people = new SvelteMap();

  roomId = $state(null);
  room = $derived(this.rooms.find(({ id }) => id === this.roomId) ?? null);
  timeline = $derived(this.roomId === null ? null : this.#getTimeline(this.roomId));
  hasUnread = $derived(this.rooms.some((room) => room.is_unread));
  /** The last message read before the channel was opened; what follows is marked as new. */
  readUpTo = $state(null);
  /** Set to make the timeline scroll to a message. */
  target = $state.raw(null);

  #timelines = new Map();
  #connection = null;
  #renewalTimer = null;
  #refreshing = null;
  #isStale = false;
  #lastTyping = 0;
  #isScrolledToEnd = true;

  // -- Session -----------------------------------------------------------------------------------

  async start() {
    if (!hasSession()) {
      this.phase = 'signed-out';
      return;
    }
    this.#connect();
  }

  async signIn(action, details) {
    await signIn(action, details);
    this.notice = null;
    this.phase = 'loading';
    this.#connect();
  }

  async signOut() {
    await request('POST', '/auth/logout').catch(() => {});
    forgetSession();
    this.#end(null);
  }

  #end(notice) {
    this.#connection?.close();
    this.#connection = null;
    clearInterval(this.#renewalTimer);
    this.#timelines.clear();
    this.people.clear();
    this.rooms = [];
    this.roomId = null;
    this.me = null;
    this.isConnected = false;
    this.notice = notice;
    this.phase = 'signed-out';
  }

  /** Run a request; when the session is over, return to the sign-in page. */
  async #guard(task) {
    try {
      return await task();
    } catch (error) {
      if (error instanceof SessionEndedError && this.phase !== 'signed-out') {
        this.#end('You have been signed out.');
      }
      throw error;
    }
  }

  request(method, path, body) {
    return this.#guard(() => request(method, path, body));
  }

  can(permission) {
    return this.permissions.has(permission);
  }

  // -- Live connection ---------------------------------------------------------------------------

  #connect() {
    this.#renewalTimer = setInterval(
      () => this.#guard(renewSession).catch(() => {}),
      RENEWAL_INTERVAL_MS,
    );
    this.#connection = new LiveConnection({
      getUrl: async () => {
        // Also renews the session if it has expired.
        await this.refresh();
        const { realtime_url: realtimeUrl } = await send('GET', '/api/server');
        const url = realtimeUrl ?? window.location.origin.replace(/^http/, 'ws');
        return `${url}/ws?token=${getAccessToken()}`;
      },
      onStatus: (status) => {
        this.isConnected = status === 'connected';
      },
      onOpen: () => this.#catchUp(),
      onEvent: (event) => this.#handle(event),
    });
  }

  /** Events may have been missed. Live ones already arrive, so nothing is missed from now on. */
  async #catchUp() {
    for (const timeline of this.#timelines.values()) timeline.isCurrent = false;
    await Promise.allSettled([this.refresh(), this.timeline?.loadLatest()]);
    for (const [roomId, timeline] of this.#timelines) {
      for (const message of timeline.pending) this.#transmit(roomId, message);
    }
    this.markRead();
  }

  #handle(event) {
    const timeline = this.#timelines.get(event.message?.room_id ?? event.room_id);
    switch (event.event) {
      case 'new_message':
        timeline?.add(event.message);
        this.#noteNewMessage(event.message);
        break;
      case 'message_updated':
        timeline?.update(event.message);
        break;
      case 'message_deleted':
        timeline?.remove(event.message_id);
        this.#noteDeletion(event);
        break;
      case 'reaction_changed':
        timeline?.setReaction(event);
        break;
      case 'thumbnails_ready':
        timeline?.showPreviews(event);
        break;
      case 'typing':
        if (event.user_id !== this.me.id) timeline?.showTyping(event.user_id);
        break;
      case 'presence_update':
        this.#notePresence(event);
        break;
      case 'pfp_updated':
        this.#notePicture(event);
        break;
      case 'server_changed':
        this.refresh().catch(() => {});
        break;
      case 'error':
        this.#noteRefusal(event);
        break;
    }
  }

  #notePresence({ user, is_online: isOnline }) {
    this.#isStale = true;
    const known = this.people.get(user.id);
    if (!isOnline && user.is_guest) this.people.delete(user.id);
    else {
      const unknown = { role_ids: [], rank: 0, is_owner: false };
      this.people.set(user.id, { ...unknown, ...known, ...user, is_online: isOnline });
    }
  }

  #notePicture({ user_id: userId, pfp_urls: pictures }) {
    this.#isStale = true;
    const person = this.people.get(userId);
    if (person) this.people.set(userId, { ...person, pfp_urls: pictures });
    if (userId === this.me.id) this.me = { ...this.me, pfp_urls: pictures };
  }

  // -- Server state ------------------------------------------------------------------------------

  /** Load everything around the messages again. Simultaneous callers share one request. */
  refresh() {
    this.#isStale = true;
    this.#refreshing ??= this.#guard(() => this.#loadState()).finally(() => {
      this.#refreshing = null;
    });
    return this.#refreshing;
  }

  async #loadState() {
    let state;
    for (let attempt = 0; attempt < MAX_REFRESHES && this.#isStale; attempt += 1) {
      this.#isStale = false;
      state = await request('GET', '/api/state');
    }
    this.settings = state.settings;
    this.me = state.me;
    this.permissions = new Set(state.permissions);
    this.roles = state.roles;
    this.categories = state.categories;
    this.rooms = state.rooms;
    const present = new Set(state.members.map(({ id }) => id));
    for (const id of [...this.people.keys()]) if (!present.has(id)) this.people.delete(id);
    for (const person of state.members) this.people.set(person.id, person);
    this.#keepRoomOpen();
    this.phase = 'ready';
  }

  #keepRoomOpen() {
    if (this.room) return;
    const last = Number(localStorage.getItem(LAST_ROOM_KEY));
    const next = this.rooms.find(({ id }) => id === last) ?? this.rooms[0];
    if (next) this.openRoom(next.id);
    else this.roomId = null;
  }

  // -- Channels ----------------------------------------------------------------------------------

  openRoom(roomId) {
    if (roomId === this.roomId) return;
    this.roomId = roomId;
    this.target = null;
    this.readUpTo = this.room?.is_unread ? (this.room.last_read_id ?? 0) : null;
    localStorage.setItem(LAST_ROOM_KEY, roomId);
    if (!this.timeline.isCurrent) this.#loadTimeline(this.timeline);
    this.markRead();
  }

  async #loadTimeline(timeline) {
    // The timeline shows the problem and offers to try again.
    await this.#guard(() => timeline.loadLatest()).catch(() => {});
    this.markRead();
  }

  reload() {
    return this.#loadTimeline(this.timeline);
  }

  #getTimeline(roomId) {
    let timeline = this.#timelines.get(roomId);
    if (!timeline) {
      timeline = new Timeline((query) => {
        const parameters = Object.entries(query).map(([name, value]) => [name, String(value)]);
        const search = new URLSearchParams(parameters);
        return this.request('GET', `/api/rooms/${roomId}/messages?${search}`);
      });
      this.#timelines.set(roomId, timeline);
    }
    return timeline;
  }

  async showMessage({ id, room_id: roomId }) {
    this.openRoom(roomId);
    await this.timeline.loadAround(id);
    this.target = { id };
  }

  /** Remember that the open channel was read, if its end is really on the screen. */
  markRead() {
    const { room, timeline } = this;
    if (!room?.is_unread || !timeline.isAtPresent || !this.isReading) return;
    const messageId = timeline.messages.at(-1)?.id;
    if (!messageId || messageId < room.last_message_id) return;
    this.#updateRoom(room.id, { is_unread: false, last_read_id: messageId });
    this.request('PUT', `/api/rooms/${room.id}/read`, { message_id: messageId }).catch(() => {});
  }

  get isReading() {
    return this.#isScrolledToEnd && document.visibilityState === 'visible';
  }

  noteScroll(isAtEnd) {
    this.#isScrolledToEnd = isAtEnd;
    if (isAtEnd) this.markRead();
  }

  #noteNewMessage({ id, room_id: roomId, sender }) {
    const room = this.rooms.find((other) => other.id === roomId);
    if (!room || id <= (room.last_message_id ?? 0)) return;
    this.#isStale = true;
    const isOwn = sender.id === this.me.id;
    if (roomId === this.roomId && !isOwn && !this.isReading && !room.is_unread) {
      this.readUpTo = room.last_message_id ?? 0;
    }
    this.#updateRoom(roomId, { last_message_id: id, is_unread: !isOwn });
    if (roomId === this.roomId) this.markRead();
  }

  #noteDeletion({ room_id: roomId, message_id: messageId }) {
    const room = this.rooms.find(({ id }) => id === roomId);
    // Only the server knows which message is the newest one now.
    if (room?.last_message_id === messageId) this.refresh().catch(() => {});
  }

  #updateRoom(roomId, changes) {
    this.rooms = this.rooms.map((room) => (room.id === roomId ? { ...room, ...changes } : room));
  }

  // -- Messages ----------------------------------------------------------------------------------

  /** @param {{ upload_id: string, filename: string }[]} attachments */
  async sendMessage(content, attachments) {
    const { roomId, timeline } = this;
    const message = {
      nonce: createNonce(),
      content,
      attachments,
      created_at: new Date().toISOString(),
      problem: null,
    };
    this.readUpTo = null;
    timeline.addPending(message);
    this.#transmit(roomId, message);
    if (!timeline.isAtPresent) await this.reload();
  }

  /**
   * Safe to repeat: the server saves a nonce once. Without a connection nothing happens
   * here, and the message goes out when the connection is back.
   */
  #transmit(roomId, message) {
    if (message.problem) return;
    this.#connection?.send({
      event: 'send_message',
      room_id: roomId,
      content: message.content,
      nonce: message.nonce,
      attachments: message.attachments.map(({ upload_id: id }) => ({ upload_id: id })),
    });
  }

  #noteRefusal({ nonce, detail, retry }) {
    for (const [roomId, timeline] of this.#timelines) {
      const message = timeline.pending.find((other) => other.nonce === nonce);
      if (!message) continue;
      if (retry) setTimeout(() => this.#resend(roomId, nonce), RESEND_DELAY_MS);
      else timeline.refuse(nonce, detail);
    }
  }

  #resend(roomId, nonce) {
    const message = this.#timelines
      .get(roomId)
      ?.pending.find((other) => other.nonce === nonce);
    if (message) this.#transmit(roomId, message);
  }

  noteTyping() {
    if (Date.now() - this.#lastTyping < TYPING_INTERVAL_MS) return;
    this.#lastTyping = Date.now();
    this.#connection?.send({ event: 'typing', room_id: this.roomId });
  }

  editMessage({ id, room_id: roomId }, content) {
    return this.request('PATCH', `/api/rooms/${roomId}/messages/${id}`, { content });
  }

  deleteMessage({ id, room_id: roomId }) {
    return this.request('DELETE', `/api/rooms/${roomId}/messages/${id}`);
  }

  toggleReaction({ id, room_id: roomId, reactions }, emoji) {
    const isMine = reactions.some(
      (reaction) => reaction.emoji === emoji && reaction.user_ids.includes(this.me.id),
    );
    const path = `/api/rooms/${roomId}/messages/${id}/reactions/${encodeURIComponent(emoji)}`;
    return this.request(isMine ? 'DELETE' : 'PUT', path);
  }

  /** The person as they are now, or as they were when they wrote. */
  describe(sender) {
    return this.people.get(sender.id) ?? sender;
  }
}

function createNonce() {
  // Not randomUUID, which browsers offer only over HTTPS and on localhost.
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, '0'),
  ).join('');
}

export const chat = new Chat();
