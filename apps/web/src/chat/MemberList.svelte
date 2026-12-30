<script>
  import { chat } from '../state/chat.svelte.js';
  import Avatar from '../ui/Avatar.svelte';
  import Icon from '../ui/Icon.svelte';

  let { onclose, openMember } = $props();

  let query = $state('');
  let everyone = $derived([...chat.people.values()]);
  let groups = $derived.by(() => {
    const wanted = query.trim().toLowerCase();
    const found = everyone
      .filter(({ username }) => username.includes(wanted))
      .sort((a, b) => a.username.localeCompare(b.username));
    const online = found.filter((person) => person.is_online);
    // Roles come highest first; everyone is listed under their highest one.
    const roleOf = (person) => chat.roles.find(({ id }) => person.role_ids.includes(id));
    return [
      ...chat.roles
        .filter((role) => !role.is_default)
        .map((role) => ({
          key: role.id,
          name: role.name,
          color: role.color,
          people: online.filter((person) => roleOf(person)?.id === role.id),
        })),
      { key: 'online', name: 'Online', color: null, people: online.filter((person) => !roleOf(person)) },
      { key: 'offline', name: 'Offline', color: null, people: found.filter((person) => !person.is_online) },
    ].filter(({ people }) => people.length);
  });
</script>

<div class="panel">
  <header>
    <h2>Members</h2>
    <button type="button" class="icon-button" aria-label="Close members" onclick={onclose}>
      <Icon name="close" />
    </button>
  </header>
  {#if everyone.length > 10}
    <input
      class="input"
      type="search"
      placeholder="Find someone"
      aria-label="Find someone"
      bind:value={query}
    />
  {/if}
  <div class="list">
    {#each groups as group (group.key)}
      <h3>
        {#if group.color}<span class="dot" style:background={group.color}></span>{/if}
        {group.name}
        <span class="count">{group.people.length}</span>
      </h3>
      <ul>
        {#each group.people as person (person.id)}
          <li>
            <button type="button" onclick={() => openMember(person)}>
              <Avatar {person} size={28} showsPresence />
              <span class="name" class:away={!person.is_online}>{person.username}</span>
              {#if person.is_guest}<small>guest</small>{/if}
            </button>
          </li>
        {/each}
      </ul>
    {:else}
      <p class="hint">Nobody found</p>
    {/each}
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

  .input {
    width: auto;
    margin: 0 var(--space-3) var(--space-2);
  }

  .list {
    flex: 1;
    min-height: 0;
    padding: 0 var(--space-2) var(--space-4);
    overflow-y: auto;
  }

  h3 {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: var(--space-3) var(--space-2) var(--space-1);
    color: var(--text-soft);
    font-size: var(--text-s);
  }

  .dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
  }

  .count {
    font-weight: 400;
    font-variant-numeric: tabular-nums;
  }

  li button {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    min-height: 40px;
    padding: 0 var(--space-2);
    border: 0;
    border-radius: var(--radius);
    background: transparent;
    text-align: left;
  }

  @media (pointer: coarse) {
    li button {
      min-height: 44px;
    }
  }

  li button:hover {
    background: var(--hover);
  }

  .name {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .away,
  small {
    color: var(--text-faint);
  }

  .hint {
    padding: var(--space-2);
  }
</style>
