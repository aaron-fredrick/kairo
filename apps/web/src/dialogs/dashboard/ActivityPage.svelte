<script>
  import { describeActivity } from '../../lib/activity.js';
  import { formatClock, formatDay, formatFull, isSameDay } from '../../lib/time.js';
  import { chat } from '../../state/chat.svelte.js';
  import { feedback } from '../../state/feedback.svelte.js';

  /** @type {{ person: { id: number, username: string } | null, oneveryone: () => void }} */
  let { person, oneveryone } = $props();

  const PAGE = 50;

  let entries = $state.raw(null);
  let hasMore = $state(false);

  async function load() {
    const parameters = new URLSearchParams({ limit: String(PAGE) });
    if (person) parameters.set('person_id', String(person.id));
    if (entries?.length) parameters.set('before_id', entries.at(-1).id);
    const page = await chat.request('GET', `/api/admin/activity?${parameters}`);
    entries = [...(entries ?? []), ...page];
    hasMore = page.length === PAGE;
  }
  feedback.attempt(load);

  const startsDay = (index) =>
    index === 0 || !isSameDay(entries[index].created_at, entries[index - 1].created_at);
</script>

{#if person}
  <div class="whose">
    <h3>What {person.username} did, and what was done to them</h3>
    <button type="button" class="button" onclick={oneveryone}>Show everyone</button>
  </div>
{/if}

{#if entries === null}
  <p class="hint" role="status">Loading…</p>
{:else}
  <ol>
    {#each entries as entry, index (entry.id)}
      {#if startsDay(index)}<li class="day">{formatDay(entry.created_at)}</li>{/if}
      <li>
        <details>
          <summary>
            <time datetime={entry.created_at}>{formatClock(entry.created_at)}</time>
            <span>{describeActivity(entry)}</span>
          </summary>
          <p>
            {formatFull(entry.created_at)}
            {#if entry.trace_id}<br />Trace ID, to find it in the logs: <code>{entry.trace_id}</code>{/if}
          </p>
        </details>
      </li>
    {:else}
      <li class="hint">Nothing was recorded yet.</li>
    {/each}
  </ol>
  {#if hasMore}
    <button type="button" class="button" onclick={() => feedback.attempt(load)}>Show older</button>
  {/if}
{/if}
<p class="hint">Old entries are deleted by themselves, after 90 days unless the server is set up differently. What people write is never listed here.</p>

<style>
  .whose {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2) var(--space-4);
    margin-bottom: var(--space-2);
  }

  h3 {
    font-size: 1rem;
    overflow-wrap: anywhere;
  }

  .day {
    padding: var(--space-3) 0 var(--space-1);
    color: var(--text-soft);
    font-size: var(--text-s);
    font-weight: 600;
  }

  summary {
    display: grid;
    grid-template-columns: var(--rail) minmax(0, 1fr);
    align-items: baseline;
    padding: 6px 0;
    border-radius: var(--radius);
    cursor: pointer;
    list-style: none;
    overflow-wrap: anywhere;
  }

  summary::-webkit-details-marker {
    display: none;
  }

  summary:hover {
    background: var(--hover);
  }

  time {
    color: var(--text-faint);
    font-size: var(--text-s);
    font-variant-numeric: tabular-nums;
  }

  details p {
    padding: 0 0 var(--space-2) var(--rail);
    color: var(--text-soft);
    font-size: var(--text-s);
    overflow-wrap: anywhere;
  }

  .hint {
    margin-top: var(--space-3);
  }

  @media (pointer: coarse) {
    summary {
      padding: 11px 0;
    }
  }
</style>
