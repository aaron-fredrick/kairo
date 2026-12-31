// @vitest-environment jsdom
// The whole web app, with a stand-in for the server.
import { cleanup, render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import App from './App.svelte';
import { chat } from './state/chat.svelte.js';

const ME = { id: 1, username: 'quiet-otter', is_guest: true, pfp_urls: null };
const MIA = { id: 2, username: 'mia', is_guest: false, pfp_urls: null };
const person = (user) => ({ ...user, role_ids: [], rank: 0, is_owner: false, is_online: true });

const message = (id, sender, content, changes = {}) => ({
  id,
  room_id: 1,
  content,
  sender,
  nonce: null,
  created_at: '2026-12-01T12:00:00Z',
  edited_at: null,
  attachments: [],
  reactions: [],
  ...changes,
});

class Server {
  info = { name: 'Friends', join_policy: 'open', allow_guests: true, needs_password: false };
  permissions = ['send_messages', 'add_reactions'];
  messages = [];
  refusal = null;
  requests = [];
  socket = null;

  answer(method, path, body) {
    this.requests.push({ method, path, body });
    if (path.startsWith('/api/server')) return { is_invite_valid: null, ...this.info };
    if (path.startsWith('/auth/')) {
      if (this.refusal) return this.refusal;
      return { access_token: 'access', refresh_token: 'refresh', expires_in: 900 };
    }
    if (path === '/api/state') {
      const room = { id: 1, name: 'public', description: '', is_private: false, is_unread: false };
      return {
        settings: this.info,
        me: person(ME),
        permissions: this.permissions,
        roles: [],
        categories: [],
        rooms: [{ ...room, category_id: null, last_message_id: null, last_read_id: null }],
        members: [person(ME), person(MIA)],
      };
    }
    if (path.startsWith('/api/rooms/1/messages')) return this.messages;
    return {};
  }
}

let server;

beforeEach(() => {
  server = new Server();
  localStorage.clear();
  window.location.hash = '';
  vi.stubGlobal('fetch', async (path, { method, body }) => {
    const answer = server.answer(method, path, body && JSON.parse(body));
    return new Response(JSON.stringify(answer), { status: answer.detail ? 401 : 200 });
  });
  vi.stubGlobal(
    'WebSocket',
    class {
      static OPEN = 1;
      readyState = 1;
      /** @type {() => void} */
      onopen;
      sent = [];
      constructor() {
        server.socket = this;
        setTimeout(() => this.onopen?.());
      }
      send(text) {
        this.sent.push(JSON.parse(text));
      }
      close() {}
    },
  );
  // What browsers have and jsdom does not.
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {} }));
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  );
  Element.prototype.scrollIntoView = () => {};
});

afterEach(async () => {
  // What the app knows lives as long as the page, here for all tests.
  await chat.signOut();
  cleanup();
  vi.unstubAllGlobals();
});

function open() {
  render(App);
  return userEvent.setup();
}

async function join() {
  const user = open();
  await user.click(await screen.findByRole('button', { name: 'Join as a guest' }));
  return { user, field: await screen.findByRole('textbox', { name: 'Message public' }) };
}

const receive = (event) => server.socket.onmessage({ data: JSON.stringify(event) });

it('shows a message at once, and once only when the server confirms it', async () => {
  const { user, field } = await join();
  await user.type(field, 'hello{Enter}');
  expect(await screen.findByText('hello')).toBeInstanceOf(HTMLElement);
  expect(field).toHaveProperty('value', '');

  const [sent] = server.socket.sent.filter(({ event }) => event === 'send_message');
  expect(sent).toMatchObject({ room_id: 1, content: 'hello', attachments: [] });
  receive({ event: 'new_message', message: message(5, ME, 'hello', { nonce: sent.nonce }) });
  await waitFor(() => expect(document.querySelector('#message-5')).not.toBeNull());
  expect(screen.getAllByText('hello')).toHaveLength(1);
});

it('says why a message was refused', async () => {
  const { user, field } = await join();
  await user.type(field, 'hello{Enter}');
  const { nonce } = server.socket.sent.find(({ event }) => event === 'send_message');
  receive({ event: 'error', detail: 'You may not write here', nonce, retry: false });
  const problem = await screen.findByText(/Not sent\. You may not write here/);
  await user.click(within(problem).getByRole('button', { name: 'Remove' }));
  expect(screen.queryByText('hello')).toBeNull();
});

it('shows what others write as text, never as part of the page', async () => {
  server.messages = [message(3, MIA, '<img src=x onerror=alert(1)>')];
  await join();
  expect(await screen.findByText('<img src=x onerror=alert(1)>')).toBeInstanceOf(HTMLElement);
  expect(document.querySelector('img[src="x"]')).toBeNull();
});

it('has no field to write in without the permission', async () => {
  server.permissions = [];
  const user = open();
  await user.click(await screen.findByRole('button', { name: 'Join as a guest' }));
  expect(await screen.findByText(/your roles do not allow writing/)).toBeInstanceOf(HTMLElement);
  expect(screen.queryByRole('textbox')).toBeNull();
});

it('keeps what was typed when signing in fails', async () => {
  server.refusal = { detail: 'Wrong username or password' };
  const user = open();
  await user.click(await screen.findByRole('button', { name: 'Sign in' }));
  await user.type(screen.getByLabelText('Username'), 'mia');
  await user.type(screen.getByLabelText('Password'), 'wrong-password');
  await user.click(screen.getByRole('button', { name: 'Sign in' }));
  const problem = await screen.findByText('Wrong username or password');
  expect(problem.getAttribute('role')).toBe('alert');
  expect(screen.getByLabelText('Username')).toHaveProperty('value', 'mia');
});

it('offers only sign-in where an invite is needed', async () => {
  server.info = { ...server.info, join_policy: 'invite_only' };
  open();
  expect(await screen.findByText(/You need an invite link to join/)).toBeInstanceOf(HTMLElement);
  expect(screen.queryByRole('button', { name: 'Join as a guest' })).toBeNull();
});

it('uses the invite from the address', async () => {
  server.info = { ...server.info, join_policy: 'invite_only', is_invite_valid: true };
  window.location.hash = '#invite=abc123';
  const user = open();
  await user.type(await screen.findByLabelText(/Username/), 'max');
  await user.type(screen.getByLabelText(/Password/), 'a-good-long-password');
  await user.click(screen.getByRole('button', { name: 'Create an account' }));
  await waitFor(() => {
    const request = server.requests.find(({ path }) => path === '/auth/register');
    expect(request?.body).toMatchObject({ username: 'max', invite: 'abc123' });
  });
});
