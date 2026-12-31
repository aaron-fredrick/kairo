import { deleteCookie, getCookie, setCookie } from './cookies.js';

const TOKEN_COOKIE = 'kairo_token';
const REFRESH_TOKEN_KEY = 'kairo_refresh_token';
const OTHER_TAB_WAIT_MS = 2000;

export class ApiError extends Error {
  /** @param {string} message text for people @param {number} status 0 if there was no answer */
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

/** The session is over; signing in again is the only way on. */
export class SessionEndedError extends ApiError {
  constructor() {
    super('You have been signed out', 401);
  }
}

// -- Session -------------------------------------------------------------------------------------

export function hasSession() {
  return localStorage.getItem(REFRESH_TOKEN_KEY) !== null;
}

export function getAccessToken() {
  return getCookie(TOKEN_COOKIE);
}

function saveSession(session) {
  // Images load without headers, so the access token must also be in a cookie.
  setCookie(TOKEN_COOKIE, session.access_token, session.expires_in);
  // Kept out of cookies, so it is not sent along with every request.
  localStorage.setItem(REFRESH_TOKEN_KEY, session.refresh_token);
}

export function forgetSession() {
  deleteCookie(TOKEN_COOKIE);
  localStorage.removeItem(REFRESH_TOKEN_KEY);
}

/** @param {'join' | 'register' | 'login'} action */
export async function signIn(action, details) {
  saveSession(await send('POST', `/auth/${action}`, details));
}

async function renew() {
  const refreshToken = localStorage.getItem(REFRESH_TOKEN_KEY);
  if (!refreshToken) throw new SessionEndedError();
  try {
    saveSession(await send('POST', '/auth/refresh', { refresh_token: refreshToken }));
  } catch (error) {
    // Only a clear "no" ends the session; a server that is restarting must not cost an account.
    if (error.status !== 401) throw error;
    if (await wasRenewedElsewhere(refreshToken)) return;
    forgetSession();
    throw new SessionEndedError();
  }
}

/** Without locks, another tab may have used the token first and still be saving the new one. */
async function wasRenewedElsewhere(refreshToken) {
  const isReplaced = () => localStorage.getItem(REFRESH_TOKEN_KEY) !== refreshToken;
  if (!navigator.locks && !isReplaced()) {
    await new Promise((resolve) => setTimeout(resolve, OTHER_TAB_WAIT_MS));
  }
  return hasSession() && isReplaced();
}

let pendingRenewal = null;

/**
 * Get a new access token. A refresh token works once, so simultaneous callers
 * share one renewal, and browser tabs take turns.
 */
export function renewSession() {
  pendingRenewal ??= withTabLock(renew).finally(() => {
    pendingRenewal = null;
  });
  return pendingRenewal;
}

function withTabLock(task) {
  // Browsers offer locks only over HTTPS and on localhost.
  return navigator.locks ? navigator.locks.request('kairo-session', task) : task();
}

// -- Requests ------------------------------------------------------------------------------------

/** Send a request as the signed-in user, renewing the session first if it has expired. */
export async function request(method, path, body) {
  try {
    return await send(method, path, body, getAccessToken());
  } catch (error) {
    if (error.status !== 401) throw error;
  }
  await renewSession();
  return send(method, path, body, getAccessToken());
}

export async function send(method, path, body, token) {
  /** @type {Record<string, string>} */
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body && !(body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, { method, headers, body });
  } catch {
    throw new ApiError('The server cannot be reached', 0);
  }
  if (!response.ok) throw new ApiError(await describeProblem(response), response.status);
  return response.status === 204 ? null : response.json();
}

async function describeProblem(response) {
  try {
    return describeDetail((await response.json()).detail);
  } catch {
    return `The server answered with an error (${response.status})`;
  }
}

/** Refused fields come as a list, other problems as a text. */
function describeDetail(detail) {
  if (typeof detail === 'string') return detail;
  return detail.map(({ loc, msg }) => `${String(loc.at(-1)).replaceAll('_', ' ')}: ${msg}`).join('. ');
}

/**
 * Upload a file, renewing the session first if it has expired.
 *
 * @param {File} file
 * @param {(percent: number) => void} onProgress
 * @returns {{ done: Promise<{ upload_id: string }>, cancel: () => void }}
 */
export function uploadFile(file, onProgress) {
  const cancellation = new AbortController();
  const { signal } = cancellation;
  const upload = async () => {
    // The cookie is gone once the token expires. Asking first saves sending a large file twice.
    if (!getAccessToken()) await renewSession();
    try {
      return await sendFile(file, onProgress, signal);
    } catch (error) {
      if (error.status !== 401) throw error;
    }
    await renewSession();
    return sendFile(file, onProgress, signal);
  };
  return { done: upload(), cancel: () => cancellation.abort() };
}

/** Uses XHR, because fetch does not report progress. */
function sendFile(file, onProgress, signal) {
  return new Promise((resolve, reject) => {
    const interrupt = () => reject(new ApiError('The upload was interrupted', 0));
    if (signal.aborted) {
      interrupt();
      return;
    }
    const xhr = new XMLHttpRequest();
    const form = new FormData();
    form.append('file', file);
    xhr.open('POST', '/api/data/upload/file');
    xhr.setRequestHeader('Authorization', `Bearer ${getAccessToken()}`);
    xhr.upload.onprogress = ({ loaded, total }) => onProgress(Math.round((loaded / total) * 100));
    xhr.onload = () => {
      const body = parseJson(xhr.responseText);
      if (xhr.status < 300) resolve(body);
      else reject(new ApiError(body?.detail ?? 'The upload failed', xhr.status));
    };
    xhr.onerror = interrupt;
    xhr.onabort = interrupt;
    signal.addEventListener('abort', () => xhr.abort());
    xhr.send(form);
  });
}

function parseJson(text) {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}
