<script>
  import { untrack } from 'svelte';
  import { chat } from '../state/chat.svelte.js';
  import Dialog from '../ui/Dialog.svelte';

  let { room = null, categoryId = null, onclose } = $props();

  let details = $state(
    untrack(() => ({
      name: room?.name ?? '',
      description: room?.description ?? '',
      category_id: room?.category_id ?? categoryId,
      is_private: room?.is_private ?? false,
      role_ids: room?.role_ids ?? [],
    })),
  );
  let problem = $state('');
  let choosableRoles = $derived(
    chat.roles.filter((role) => !role.is_default && !role.permissions.includes('administrator')),
  );

  async function save(event) {
    event.preventDefault();
    problem = '';
    try {
      const path = room ? `/api/rooms/${room.id}` : '/api/rooms';
      const body = { ...details, description: details.description || null };
      const saved = await chat.request(room ? 'PUT' : 'POST', path, body);
      onclose();
      if (!room) {
        await chat.refresh();
        chat.openRoom(saved.id);
      }
    } catch (error) {
      problem = error.message;
    }
  }
</script>

<Dialog title={room ? 'Edit channel' : 'New channel'} {onclose}>
  <form class="form" onsubmit={save}>
    <label class="field">
      <span>Name</span>
      <input class="input" bind:value={details.name} required maxlength="50" />
    </label>
    <label class="field">
      <span>Description</span>
      <input class="input" bind:value={details.description} maxlength="200" />
      <small>Optional, shown next to the name</small>
    </label>
    {#if chat.categories.length}
      <label class="field">
        <span>Category</span>
        <select class="input" bind:value={details.category_id}>
          <option value={null}>None</option>
          {#each chat.categories as category (category.id)}
            <option value={category.id}>{category.name}</option>
          {/each}
        </select>
      </label>
    {/if}
    <div>
      <label class="check">
        <input type="checkbox" bind:checked={details.is_private} />
        <span>
          Private
          <small>Only administrators and the roles you choose can see it</small>
        </span>
      </label>
      {#if details.is_private}
        <fieldset>
          <legend>Roles that can see it</legend>
          {#each choosableRoles as role (role.id)}
            <label class="check">
              <input type="checkbox" value={role.id} bind:group={details.role_ids} />
              <span>{role.name}</span>
            </label>
          {:else}
            <p class="hint">There are no other roles yet. You can add some in the settings.</p>
          {/each}
        </fieldset>
      {/if}
    </div>
    {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
    <div class="actions">
      <button class="button primary">{room ? 'Save' : 'Create channel'}</button>
      <button type="button" class="button" onclick={onclose}>Cancel</button>
    </div>
  </form>
</Dialog>

<style>
  fieldset {
    margin: var(--space-2) 0 0;
    padding: 0 0 0 30px;
    border: 0;
  }

  legend {
    padding: 0;
    color: var(--text-soft);
    font-size: var(--text-s);
  }
</style>
