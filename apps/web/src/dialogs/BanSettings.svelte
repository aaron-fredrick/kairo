<script>
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';
  import Avatar from '../ui/Avatar.svelte';

  let banned = $state.raw(null);

  async function load() {
    banned = await chat.request('GET', '/api/bans');
  }
  feedback.attempt(load);

  const lift = (person) =>
    feedback.attempt(async () => {
      await chat.request('DELETE', `/api/bans/${person.id}`);
      await load();
    }, `${person.username} may come back`);
</script>

{#if banned === null}
  <p class="hint" role="status">Loading…</p>
{:else}
  <ul>
    {#each banned as person (person.id)}
      <li>
        <Avatar {person} />
        <span>{person.username}{#if person.reason}<small>{person.reason}</small>{/if}</span>
        <button type="button" class="button" onclick={() => lift(person)}>Lift ban</button>
      </li>
    {:else}
      <li class="hint">Nobody is banned.</li>
    {/each}
  </ul>
{/if}

<style>
  li {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-2) 0;
  }

  li span {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  small {
    display: block;
    color: var(--text-soft);
  }
</style>
