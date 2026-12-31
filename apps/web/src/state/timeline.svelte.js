export const PAGE = 100;
const MAX_ATTEMPTS = 3;
const TYPING_SHOWN_MS = 5000;

/**
 * The messages of one channel, as far as they are loaded, and those still being sent.
 *
 * Live events and loaded pages overlap, so everything here may arrive twice or in any order.
 */
export class Timeline {
  messages = $state.raw([]);
  /** Sent by this app but not confirmed yet, oldest first. */
  pending = $state.raw([]);
  typingIds = $state.raw([]);
  isLoading = $state(false);
  problem = $state(null);
  hasOlder = $state(false);
  /** False while looking at an older part; new messages are then not added. */
  isAtPresent = $state(true);
  /** False until loaded, and again when events were missed. */
  isCurrent = false;

  #fetch;
  #typingTimers = new Map();
  /** Whether something changed while a page was on its way, which may lack that change. */
  #changedMeanwhile = false;

  /** @param {(query: { before?: number, after?: number, limit: number }) => Promise<object[]>} fetch */
  constructor(fetch) {
    this.#fetch = fetch;
  }

  // -- Loading -----------------------------------------------------------------------------------

  /** Load the newest messages, or bring those already shown up to date. */
  async loadLatest() {
    await this.#load(async () => {
      const shown = new Set(this.messages.map(({ id }) => id));
      const page = await this.#fetchSettled({ limit: PAGE });
      const [first, last] = [page[0]?.id ?? 0, page.at(-1)?.id ?? 0];
      // Without an overlap there may be a gap, so the older part is loaded again when needed.
      const isConnected = this.isAtPresent && page.some(({ id }) => shown.has(id));
      const older = isConnected ? this.messages.filter(({ id }) => id < first) : [];
      const arrived = this.isAtPresent
        ? this.messages.filter(({ id }) => id > last && !shown.has(id))
        : [];
      if (!isConnected) this.hasOlder = page.length === PAGE;
      this.#replace([...older, ...page, ...arrived]);
      this.isAtPresent = true;
      this.isCurrent = true;
    });
  }

  async loadOlder() {
    if (!this.hasOlder || this.isLoading || this.messages.length === 0) return;
    await this.#load(async () => {
      const page = await this.#fetchSettled({ before: this.messages[0].id, limit: PAGE });
      this.hasOlder = page.length === PAGE;
      this.#replace([...page, ...this.messages]);
    });
  }

  async loadNewer() {
    if (this.isAtPresent || this.isLoading) return;
    await this.#load(async () => {
      const page = await this.#fetchSettled({ after: this.messages.at(-1).id, limit: PAGE });
      this.#replace([...this.messages, ...page]);
      this.isAtPresent = page.length < PAGE;
    });
  }

  /** Show the part around one message, which may be long ago. */
  async loadAround(messageId) {
    if (this.messages.some(({ id }) => id === messageId)) return;
    const wasAtPresent = this.isAtPresent;
    this.isAtPresent = false;
    try {
      await this.#load(async () => {
        const older = await this.#fetchSettled({ before: messageId + 1, limit: PAGE / 2 });
        const newer = await this.#fetchSettled({ after: messageId, limit: PAGE / 2 });
        this.hasOlder = older.length === PAGE / 2;
        this.#replace([...older, ...newer]);
        this.isAtPresent = newer.length < PAGE / 2;
        this.isCurrent = true;
      });
    } catch (error) {
      this.isAtPresent = wasAtPresent;
      throw error;
    }
  }

  async #load(task) {
    this.isLoading = true;
    this.problem = null;
    try {
      await task();
    } catch (error) {
      this.problem = error.message;
      throw error;
    } finally {
      this.isLoading = false;
    }
  }

  async #fetchSettled(query) {
    let page;
    for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt += 1) {
      this.#changedMeanwhile = false;
      page = await this.#fetch(query);
      if (!this.#changedMeanwhile) break;
    }
    return page;
  }

  #replace(messages) {
    const byId = new Map(messages.map((message) => [message.id, message]));
    this.messages = [...byId.values()].sort((a, b) => a.id - b.id);
    this.#confirm(messages);
  }

  // -- Live events -------------------------------------------------------------------------------

  add(message) {
    this.#confirm([message]);
    this.#stopTyping(message.sender.id);
    if (!this.isAtPresent) this.#changedMeanwhile = true;
    else this.#replace([...this.messages, message]);
  }

  update(message) {
    this.#change(message.id, () => message);
  }

  remove(messageId) {
    this.#changedMeanwhile = true;
    this.messages = this.messages.filter(({ id }) => id !== messageId);
  }

  setReaction({ message_id: messageId, emoji, user_id: userId, is_added: isAdded }) {
    this.#change(messageId, (message) => {
      const others = (reaction) => reaction.user_ids.filter((id) => id !== userId);
      let reactions = message.reactions;
      if (isAdded && !reactions.some((reaction) => reaction.emoji === emoji)) {
        reactions = [...reactions, { emoji, user_ids: [] }];
      }
      reactions = reactions
        .map((reaction) =>
          reaction.emoji === emoji
            ? { emoji, user_ids: isAdded ? [...others(reaction), userId] : others(reaction) }
            : reaction,
        )
        .filter((reaction) => reaction.user_ids.length > 0);
      return { ...message, reactions };
    });
  }

  showPreviews({ attachment_id: attachmentId, thumbnails }) {
    const message = this.messages.find(({ attachments }) =>
      attachments.some((attachment) => attachment.attachment_id === attachmentId),
    );
    this.#change(message?.id, ({ attachments, ...rest }) => ({
      ...rest,
      attachments: attachments.map((attachment) =>
        attachment.attachment_id === attachmentId
          ? { ...attachment, thumbnails, thumbnails_ready: true }
          : attachment,
      ),
    }));
  }

  #change(messageId, change) {
    this.#changedMeanwhile = true;
    this.messages = this.messages.map((message) =>
      message.id === messageId ? change(message) : message,
    );
  }

  // -- Sending -----------------------------------------------------------------------------------

  addPending(message) {
    this.pending = [...this.pending, message];
  }

  refuse(nonce, problem) {
    this.pending = this.pending.map((message) =>
      message.nonce === nonce ? { ...message, problem } : message,
    );
  }

  discard(nonce) {
    this.pending = this.pending.filter((message) => message.nonce !== nonce);
  }

  #confirm(messages) {
    const nonces = new Set(messages.map(({ nonce }) => nonce));
    if (this.pending.some(({ nonce }) => nonces.has(nonce))) {
      this.pending = this.pending.filter(({ nonce }) => !nonces.has(nonce));
    }
  }

  // -- Typing ------------------------------------------------------------------------------------

  showTyping(userId) {
    clearTimeout(this.#typingTimers.get(userId));
    this.#typingTimers.set(
      userId,
      setTimeout(() => this.#stopTyping(userId), TYPING_SHOWN_MS),
    );
    if (!this.typingIds.includes(userId)) this.typingIds = [...this.typingIds, userId];
  }

  #stopTyping(userId) {
    clearTimeout(this.#typingTimers.get(userId));
    this.#typingTimers.delete(userId);
    this.typingIds = this.typingIds.filter((id) => id !== userId);
  }
}
