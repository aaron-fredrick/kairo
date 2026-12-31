// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  ApiError,
  forgetSession,
  hasSession,
  request,
  SessionEndedError,
  signIn,
  uploadFile,
} from './api.js';

const answer = (status, body) => new Response(JSON.stringify(body), { status });
const session = (name) => ({ access_token: name, refresh_token: `r-${name}`, expires_in: 900 });

/** Accepts one access token, and exchanges a refresh token for it once. */
let server;

beforeEach(async () => {
  server = { valid: 'first', renewals: 0, renew: () => answer(200, session('second')) };
  vi.stubGlobal('fetch', async (path, { headers }) => {
    if (path === '/auth/join') return answer(200, session('first'));
    if (path === '/auth/refresh') {
      server.renewals += 1;
      return server.renew();
    }
    const isValid = headers.Authorization === `Bearer ${server.valid}`;
    return isValid ? answer(200, { path }) : answer(401, { detail: 'Expired' });
  });
  await signIn('join', {});
});

afterEach(() => {
  forgetSession();
  vi.unstubAllGlobals();
});

it('renews an expired session once for all waiting requests', async () => {
  server.valid = 'second';
  const answers = await Promise.all(['/a', '/b', '/c'].map((path) => request('GET', path)));
  expect(answers).toEqual([{ path: '/a' }, { path: '/b' }, { path: '/c' }]);
  expect(server.renewals).toBe(1);
});

it('ends the session when the server refuses to renew it', async () => {
  server.valid = 'none';
  server.renew = () => answer(401, { detail: 'Used before' });
  await expect(request('GET', '/a')).rejects.toBeInstanceOf(SessionEndedError);
  expect(hasSession()).toBe(false);
});

it('keeps the session that another tab renewed at the same time', async () => {
  server.valid = 'second';
  server.renew = () => {
    // The other tab was faster, and saves its new session a moment after our refusal.
    setTimeout(() => {
      document.cookie = 'kairo_token=second;path=/';
      localStorage.setItem('kairo_refresh_token', 'r-second');
    }, 100);
    return answer(401, { detail: 'Used before' });
  };
  expect(await request('GET', '/a')).toEqual({ path: '/a' });
  expect(localStorage.getItem('kairo_refresh_token')).toBe('r-second');
});

it('keeps the session while the server is broken', async () => {
  server.valid = 'none';
  server.renew = () => new Response('Bad gateway', { status: 502 });
  await expect(request('GET', '/a')).rejects.toMatchObject({
    status: 502,
    message: 'The server answered with an error (502)',
  });
  expect(hasSession()).toBe(true);
});

it('explains problems in words', async () => {
  const detail = [{ loc: ['body', 'server_password'], msg: 'Field required' }];
  vi.stubGlobal('fetch', async () => answer(422, { detail }));
  await expect(request('POST', '/a', {})).rejects.toThrow('server password: Field required');
  vi.stubGlobal('fetch', async () => Promise.reject(new TypeError('Failed to fetch')));
  await expect(request('GET', '/a')).rejects.toEqual(
    new ApiError('The server cannot be reached', 0),
  );
});

describe('uploading a file', () => {
  const file = new File(['text'], 'notes.txt');
  let uploads;

  beforeEach(() => {
    uploads = [];
    vi.stubGlobal(
      'XMLHttpRequest',
      class {
        upload = {};
        /** @type {() => void} */
        onload;
        /** @type {() => void} */
        onabort;
        open() {}
        setRequestHeader(_name, value) {
          this.token = value.replace('Bearer ', '');
        }
        send() {
          uploads.push(this.token);
          const isValid = this.token === server.valid;
          this.status = isValid ? 201 : 401;
          this.responseText = JSON.stringify(isValid ? { upload_id: 'u1' } : { detail: 'Expired' });
          setTimeout(() => this.onload());
        }
        abort() {
          this.onabort();
        }
      },
    );
  });

  it('renews a refused session and tries again', async () => {
    server.valid = 'second';
    expect(await uploadFile(file, () => {}).done).toEqual({ upload_id: 'u1' });
    expect(uploads).toEqual(['first', 'second']);
  });

  it('does not send the file before renewing a session known to be over', async () => {
    server.valid = 'second';
    document.cookie = 'kairo_token=;max-age=0;path=/';
    expect(await uploadFile(file, () => {}).done).toEqual({ upload_id: 'u1' });
    expect(uploads).toEqual(['second']);
  });

  it('sends nothing when cancelled while the session is renewed', async () => {
    document.cookie = 'kairo_token=;max-age=0;path=/';
    const { done, cancel } = uploadFile(file, () => {});
    cancel();
    await expect(done).rejects.toThrow('The upload was interrupted');
    expect(uploads).toEqual([]);
  });
});
