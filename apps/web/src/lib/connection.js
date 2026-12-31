const FIRST_RETRY_MS = 500;
const LAST_RETRY_MS = 15_000;
const PING_INTERVAL_MS = 20_000;
/** The server answers every ping, so silence this long means the connection is dead. */
const SILENCE_LIMIT_MS = 45_000;

/**
 * Keeps the live connection open: reconnects with growing pauses until closed.
 * What is sent and received is up to the caller; see docs/architecture/protocol.md.
 */
export class LiveConnection {
  #handlers;
  #socket = null;
  #retryTimer = null;
  #pingTimer = null;
  #retries = 0;
  #lastHeard = 0;
  #isOpening = false;
  #isClosed = false;

  /**
   * @param {{
   *   getUrl: () => Promise<string>,
   *   onOpen: () => void,
   *   onEvent: (event: object) => void,
   *   onStatus: (status: 'connecting' | 'connected') => void,
   * }} handlers `getUrl` runs before every attempt, so it can renew the session; if it
   *   throws, the attempt counts as failed.
   */
  constructor(handlers) {
    this.#handlers = handlers;
    window.addEventListener('online', this.#retryNow);
    this.#pingTimer = setInterval(() => this.#checkAlive(), PING_INTERVAL_MS);
    this.#open();
  }

  /** Send if connected; return whether it was handed over. That does not mean it arrived. */
  send(body) {
    if (this.#socket?.readyState !== WebSocket.OPEN) return false;
    this.#socket.send(JSON.stringify(body));
    return true;
  }

  close() {
    this.#isClosed = true;
    window.removeEventListener('online', this.#retryNow);
    clearInterval(this.#pingTimer);
    clearTimeout(this.#retryTimer);
    this.#drop();
  }

  async #open() {
    this.#isOpening = true;
    this.#handlers.onStatus('connecting');
    let url;
    try {
      url = await this.#handlers.getUrl();
    } catch (e) {
      console.warn('Could not prepare the connection', e);
    } finally {
      this.#isOpening = false;
    }
    if (this.#isClosed) return;
    if (!url) {
      this.#scheduleRetry();
      return;
    }

    const socket = new WebSocket(url);
    this.#socket = socket;
    this.#lastHeard = Date.now();
    socket.onopen = () => {
      this.#retries = 0;
      this.#handlers.onStatus('connected');
      this.#handlers.onOpen();
    };
    socket.onmessage = ({ data }) => {
      this.#lastHeard = Date.now();
      this.#handlers.onEvent(JSON.parse(data));
    };
    socket.onclose = () => this.#reconnect();
  }

  #retryNow = () => {
    if (this.#socket || this.#isOpening) return;
    clearTimeout(this.#retryTimer);
    this.#open();
  };

  #reconnect() {
    this.#drop();
    this.#handlers.onStatus('connecting');
    this.#scheduleRetry();
  }

  #scheduleRetry() {
    const longest = Math.min(FIRST_RETRY_MS * 2 ** this.#retries, LAST_RETRY_MS);
    this.#retries += 1;
    // Random, so that everyone does not return at the same moment after a restart.
    const delay = longest * (0.5 + Math.random() / 2);
    this.#retryTimer = setTimeout(() => this.#open(), delay);
  }

  #checkAlive() {
    if (!this.#socket) return;
    // Closing a dead connection can take minutes, so do not wait for it.
    if (Date.now() - this.#lastHeard > SILENCE_LIMIT_MS) this.#reconnect();
    else this.send({ event: 'ping' });
  }

  #drop() {
    const socket = this.#socket;
    this.#socket = null;
    if (!socket) return;
    socket.onopen = socket.onmessage = socket.onclose = null;
    socket.close();
  }
}
