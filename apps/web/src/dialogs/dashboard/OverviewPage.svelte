<script>
  import { formatSize } from '../../lib/text.js';
  import { chat } from '../../state/chat.svelte.js';
  import { feedback } from '../../state/feedback.svelte.js';
  import Avatar from '../../ui/Avatar.svelte';

  let { onpicked } = $props();

  const NAMES = { database: 'The database', storage: 'The file storage', redis: 'Redis' };

  let overview = $state.raw(null);
  let online = $derived(
    [...chat.people.values()]
      .filter((person) => person.is_online)
      .sort((a, b) => a.username.localeCompare(b.username)),
  );
  let failed = $derived(
    Object.entries(overview?.checks ?? {})
      .filter(([, isWorking]) => !isWorking)
      .map(([name]) => NAMES[name] ?? name),
  );
  let numbers = $derived(
    overview && [
      ['Members', overview.members],
      ['Messages', overview.messages, `${overview.messages_today.toLocaleString()} in 24 hours`],
      ['Files', overview.files, formatSize(overview.files_bytes)],
      ['Previews waiting', overview.previews_waiting],
      ['Failed sign-ins', overview.failed_sign_ins_today, 'in 24 hours'],
    ],
  );

  feedback.attempt(async () => {
    overview = await chat.request('GET', '/api/admin/overview');
  });
</script>

{#if overview === null}
  <p class="hint" role="status">Loading…</p>
{:else}
  {#each failed as name (name)}
    <p class="problem" role="alert">{name} does not answer. The server's log says why.</p>
  {/each}
  <dl>
    {#each numbers as [name, value, detail] (name)}
      <div>
        <dt>{name}</dt>
        <dd>{value.toLocaleString()}{#if detail}<small>{detail}</small>{/if}</dd>
      </div>
    {/each}
  </dl>
{/if}

<h3>Online now <span>{online.length}</span></h3>
<ul>
  {#each online as person (person.id)}
    <li>
      <button type="button" onclick={() => onpicked(person)}>
        <Avatar {person} size={28} showsPresence />
        <span>{person.username}</span>
        {#if person.is_guest}<small>guest</small>{/if}
      </button>
    </li>
  {/each}
</ul>
{#if overview}<p class="hint">Kairo {overview.version}</p>{/if}

<style>
  dl {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
    gap: var(--space-4) var(--space-5);
    margin: 0;
  }

  dt {
    color: var(--text-soft);
    font-size: var(--text-s);
  }

  dd {
    margin: 0;
    font-size: var(--text-xl);
    font-variant-numeric: tabular-nums;
    line-height: 1.3;
  }

  dd small {
    display: block;
    color: var(--text-faint);
    font-size: var(--text-s);
  }

  h3 {
    margin-top: var(--space-5);
    padding-top: var(--space-4);
    border-top: 1px solid var(--line);
    font-size: 1rem;
  }

  h3 span {
    color: var(--text-soft);
    font-weight: 400;
  }

  ul {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    margin: var(--space-2) calc(-1 * var(--space-2)) var(--space-4);
  }

  button {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    min-height: 44px;
    padding: 0 var(--space-2);
    border: 0;
    border-radius: var(--radius);
    background: transparent;
    text-align: left;
  }

  button:hover {
    background: var(--hover);
  }

  button span {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  button small {
    color: var(--text-faint);
  }
</style>
