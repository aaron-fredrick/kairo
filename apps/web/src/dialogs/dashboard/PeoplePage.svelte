<script>
  import { formatShort } from '../../lib/time.js';
  import { chat } from '../../state/chat.svelte.js';
  import Avatar from '../../ui/Avatar.svelte';

  let { onpicked } = $props();

  const PAGE = 50;
  const PAUSE_MS = 300;
  const LABELS = { banned: 'banned', removed: 'removed' };

  let query = $state('');
  let people = $state.raw([]);
  let total = $state(null);
  let problem = $state('');
  let latest = 0;

  $effect(() => {
    const search = query.trim();
    const timer = setTimeout(() => load(search, 0), search ? PAUSE_MS : 0);
    return () => clearTimeout(timer);
  });

  async function load(search, offset) {
    const number = (latest += 1);
    problem = '';
    const parameters = new URLSearchParams({ search, offset: String(offset), limit: String(PAGE) });
    try {
      const page = await chat.request('GET', `/api/admin/people?${parameters}`);
      if (number !== latest) return;
      // Someone who was just here moves to the front, and would appear a second time.
      const known = new Set(offset ? people.map(({ id }) => id) : []);
      const added = page.people.filter(({ id }) => !known.has(id));
      people = offset ? [...people, ...added] : added;
      total = page.total;
    } catch (error) {
      if (number === latest) problem = error.message;
    }
  }

  // The list is a snapshot, but who is online is known live.
  const live = (person) => ({
    ...person,
    is_online: chat.people.get(person.id)?.is_online ?? false,
  });

  function describe(person) {
    const parts = [];
    if (person.is_online) parts.push('Online now');
    else if (person.last_seen_at) parts.push(`Last seen ${formatShort(person.last_seen_at)}`);
    parts.push(`${person.messages.toLocaleString()} ${person.messages === 1 ? 'message' : 'messages'}`);
    if (person.devices > 1) parts.push(`signed in on ${person.devices} devices`);
    return parts.join(', ');
  }

  const label = (person) =>
    LABELS[person.status] ?? (person.is_owner ? 'owner' : person.is_guest ? 'guest' : '');
</script>

<input
  class="input"
  type="search"
  placeholder="Find someone"
  aria-label="Find someone"
  bind:value={query}
/>
<p class="hint" role="status">
  {#if problem}{problem}
  {:else if total === null}Loading…
  {:else if total === 0}Nobody found
  {:else}{total.toLocaleString()} {total === 1 ? 'person' : 'people'}, last seen first. Choose one to see what they did.
  {/if}
</p>
<ul>
  {#each people.map(live) as person (person.id)}
    <li>
      <button type="button" onclick={() => onpicked(person)}>
        <Avatar {person} size={36} showsPresence />
        <span>
          <strong>{person.username}</strong>
          {#if label(person)}<small class={{ problem: person.status === 'banned' }}>{label(person)}</small>{/if}
          <small class="details">{describe(person)}</small>
        </span>
      </button>
    </li>
  {/each}
</ul>
{#if total > people.length && people.length}
  <button type="button" class="button" onclick={() => load(query.trim(), people.length)}>
    Show more
  </button>
{/if}

<style>
  .hint {
    padding: var(--space-2) 0;
  }

  ul {
    margin: 0 calc(-1 * var(--space-2)) var(--space-3);
  }

  li button {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    min-height: 52px;
    padding: var(--space-1) var(--space-2);
    border: 0;
    border-radius: var(--radius);
    background: transparent;
    text-align: left;
  }

  li button:hover {
    background: var(--hover);
  }

  li span {
    min-width: 0;
    overflow-wrap: anywhere;
  }

  small {
    color: var(--text-faint);
  }

  small.problem {
    color: var(--danger);
  }

  .details {
    display: block;
    color: var(--text-soft);
    font-size: var(--text-s);
  }
</style>
