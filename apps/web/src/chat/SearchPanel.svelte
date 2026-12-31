<script>
  import { formatShort } from '../lib/time.js';
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';
  import Icon from '../ui/Icon.svelte';

  let { onclose, onpicked } = $props();

  const PAGE = 25;
  const PAUSE_MS = 300;
  let query = $state('');
  let isOnlyHere = $state(false);
  let results = $state.raw([]);
  let hasMore = $state(false);
  /** @type {'idle' | 'searching' | 'done'} */
  let phase = $state('idle');
  let problem = $state('');
  let latest = 0;

  $effect(() => {
    const text = query.trim();
    const roomId = isOnlyHere ? chat.roomId : null;
    if (text.length < 2) {
      latest += 1;
      results = [];
      phase = 'idle';
      return;
    }
    const timer = setTimeout(() => search(text, roomId), PAUSE_MS);
    return () => clearTimeout(timer);
  });

  async function search(text, roomId, before) {
    const number = (latest += 1);
    phase = 'searching';
    problem = '';
    const parameters = new URLSearchParams({ q: text });
    if (roomId) parameters.set('room_id', roomId);
    if (before) parameters.set('before', before);
    try {
      const page = await chat.request('GET', `/api/search?${parameters}`);
      if (number !== latest) return;
      results = before ? [...results, ...page] : page;
      hasMore = page.length === PAGE;
    } catch (error) {
      if (number === latest) problem = error.message;
    }
    if (number === latest) phase = 'done';
  }

  async function show(message) {
    onpicked();
    await feedback.attempt(() => chat.showMessage(message));
  }

  const roomName = (id) => chat.rooms.find((room) => room.id === id)?.name ?? 'Deleted channel';
</script>

<div class="panel">
  <header>
    <h2>Search</h2>
    <button type="button" class="icon-button" aria-label="Close search" onclick={onclose}>
      <Icon name="close" />
    </button>
  </header>
  <div class="controls">
    <!-- svelte-ignore a11y_autofocus -->
    <input
      class="input"
      type="search"
      placeholder="Find messages"
      aria-label="Find messages"
      bind:value={query}
      autofocus
    />
    <label class="check">
      <input type="checkbox" bind:checked={isOnlyHere} />
      <span>Only in this channel</span>
    </label>
  </div>
  <div class="results">
    <p class="hint" role="status">
      {#if problem}{problem}
      {:else if phase === 'idle'}Type at least two letters
      {:else if phase === 'searching'}Searching…
      {:else if results.length === 0}No messages found
      {/if}
    </p>
    <ul>
      {#each results as message (message.id)}
        <li>
          <button type="button" onclick={() => show(message)}>
            <span class="where">
              <strong>{chat.describe(message.sender).username}</strong>
              in {roomName(message.room_id)}
            </span>
            <span class="text">{message.content}</span>
            <time datetime={message.created_at}>{formatShort(message.created_at)}</time>
          </button>
        </li>
      {/each}
    </ul>
    {#if hasMore && phase === 'done'}
      <button
        type="button"
        class="button"
        onclick={() => search(query.trim(), isOnlyHere ? chat.roomId : null, results.at(-1).id)}
      >
        Show older results
      </button>
    {/if}
  </div>
</div>

<style>
  .panel {
    display: flex;
    flex-direction: column;
    height: 100%;
  }

  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    min-height: 56px;
    padding: 6px var(--space-2) 6px var(--space-4);
  }

  h2 {
    font-size: 1rem;
  }

  .controls {
    padding: 0 var(--space-3) var(--space-2);
  }

  .controls .check {
    margin-top: var(--space-1);
    font-size: var(--text-s);
  }

  .results {
    flex: 1;
    min-height: 0;
    padding: 0 var(--space-2) var(--space-4);
    overflow-y: auto;
  }

  .hint {
    padding: 0 var(--space-2);
  }

  li button {
    display: grid;
    gap: 2px;
    width: 100%;
    padding: var(--space-2);
    border: 0;
    border-radius: var(--radius);
    background: transparent;
    text-align: left;
  }

  li button:hover {
    background: var(--hover);
  }

  .where,
  time {
    color: var(--text-soft);
    font-size: var(--text-s);
  }

  .where strong {
    color: var(--text);
  }

  .text {
    display: -webkit-box;
    overflow: hidden;
    overflow-wrap: anywhere;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 3;
    line-clamp: 3;
  }

  .results > .button {
    margin: var(--space-2);
  }
</style>
