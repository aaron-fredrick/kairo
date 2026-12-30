<script module>
  const PERMISSIONS = [
    ['send_messages', 'Write messages'],
    ['attach_files', 'Attach files'],
    ['add_reactions', 'React to messages'],
    ['create_invites', 'Invite people'],
    ['manage_messages', "Delete other people's messages"],
    ['manage_channels', 'Create, change and delete channels'],
    ['kick_members', 'Remove members'],
    ['ban_members', 'Ban members'],
    ['manage_roles', 'Manage roles below their own'],
    ['manage_server', 'Change the server settings'],
    ['administrator', 'Administrator: everything, in every channel'],
  ];
  const NEW_COLOR = '#7d9ec0';
</script>

<script>
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';
  import Icon from '../ui/Icon.svelte';

  /** @type {{ id?: number, name: string, color: string | null, permissions: string[], is_default?: boolean } | null} */
  let edited = $state(null);
  let ranked = $derived(chat.roles.filter((role) => !role.is_default));

  const canChange = (role) => role.position < chat.me.rank;

  function edit(role) {
    edited = { ...role, permissions: [...role.permissions] };
  }

  async function save(event) {
    event.preventDefault();
    const { id, name, color, permissions } = edited;
    const path = id ? `/api/roles/${id}` : '/api/roles';
    const task = () => chat.request(id ? 'PUT' : 'POST', path, { name, color, permissions });
    if (await feedback.attempt(task, 'Role saved')) edited = null;
  }

  async function remove() {
    const { id, name } = edited;
    const isSure = await feedback.confirm({
      title: `Delete ${name}?`,
      text: 'Everyone who has this role loses it, and with it what it allows.',
      action: 'Delete role',
    });
    if (!isSure) return;
    if (await feedback.attempt(() => chat.request('DELETE', `/api/roles/${id}`))) edited = null;
  }

  function move(index, step) {
    const order = ranked.map((role) => role.id);
    [order[index], order[index + step]] = [order[index + step], order[index]];
    feedback.attempt(() => chat.request('PUT', '/api/roles/order', { role_ids: order }));
  }
</script>

{#if edited}
  <form class="form" onsubmit={save}>
    <h3>{edited.id ? edited.name : 'New role'}</h3>
    <label class="field">
      <span>Name</span>
      <input class="input" bind:value={edited.name} required maxlength="50" />
    </label>
    {#if !edited.is_default}
      <label class="check">
        <input
          type="checkbox"
          checked={edited.color !== null}
          onchange={(event) => (edited.color = event.currentTarget.checked ? NEW_COLOR : null)}
        />
        <span>Color</span>
        {#if edited.color !== null}
          <input class="color" type="color" aria-label="Role color" bind:value={edited.color} />
        {/if}
      </label>
    {/if}
    <fieldset>
      <legend>What it allows</legend>
      {#each PERMISSIONS as [permission, label] (permission)}
        <label class="check">
          <input
            type="checkbox"
            value={permission}
            bind:group={edited.permissions}
            disabled={!chat.can(permission)}
          />
          <span>{label}</span>
        </label>
      {/each}
    </fieldset>
    <div class="actions">
      <button class="button primary">{edited.id ? 'Save role' : 'Create role'}</button>
      <button type="button" class="button" onclick={() => (edited = null)}>Back</button>
      {#if edited.id && !edited.is_default}
        <button type="button" class="button danger" onclick={remove}>Delete role</button>
      {/if}
    </div>
  </form>
{:else}
  <p class="hint">
    Roles further up rank higher. People can only act on those who rank below them.
  </p>
  <ul>
    {#each chat.roles as role, index (role.id)}
      <li>
        <span class="dot" style:background={role.color ?? 'var(--control-line)'}></span>
        <span class="name">
          {role.name}{#if role.is_default}<small>Everyone has this role</small>{/if}
        </span>
        {#if !role.is_default && canChange(role)}
          <button
            type="button"
            class="icon-button"
            aria-label="Move {role.name} up"
            disabled={index === 0 || !canChange(ranked[index - 1])}
            onclick={() => move(index, -1)}
          >
            <Icon name="up" size={18} />
          </button>
          <button
            type="button"
            class="icon-button"
            aria-label="Move {role.name} down"
            disabled={index === ranked.length - 1}
            onclick={() => move(index, 1)}
          >
            <Icon name="down" size={18} />
          </button>
        {/if}
        <button
          type="button"
          class="button"
          aria-label="Edit {role.name}"
          disabled={!canChange(role)}
          onclick={() => edit(role)}
        >
          Edit
        </button>
      </li>
    {/each}
  </ul>
  <button
    type="button"
    class="button primary"
    onclick={() => (edited = { name: '', color: null, permissions: [] })}
  >
    New role
  </button>
{/if}

<style>
  .form {
    max-width: 480px;
  }

  h3 {
    font-size: 1rem;
  }

  fieldset {
    margin: 0;
    padding: 0;
    border: 0;
  }

  legend {
    padding: 0;
    font-weight: 600;
  }

  .color {
    width: 44px;
    height: 28px;
    margin: 0;
    padding: 0;
    border: 1px solid var(--control-line);
    background: none;
  }

  ul {
    margin: var(--space-3) 0;
  }

  li {
    display: flex;
    align-items: center;
    gap: var(--space-1);
    min-height: 52px;
  }

  .dot {
    width: 10px;
    height: 10px;
    margin-right: var(--space-2);
    border-radius: 50%;
  }

  .name {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  small {
    display: block;
    color: var(--text-soft);
  }
</style>
