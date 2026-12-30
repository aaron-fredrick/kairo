<script>
  import { untrack } from 'svelte';
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';
  import Avatar from '../ui/Avatar.svelte';
  import Dialog from '../ui/Dialog.svelte';

  let { member: opened, onclose } = $props();

  // Null for someone who wrote here once but is no longer a member.
  let member = $derived(chat.people.get(opened.id));
  let isMe = $derived(opened.id === chat.me.id);
  let outranks = $derived(member && chat.me.rank > member.rank);
  let roles = $derived(chat.roles.filter((role) => !role.is_default));
  let own = $derived(roles.filter((role) => member?.role_ids.includes(role.id)));
  let canSetRoles = $derived(
    member && !member.is_guest && chat.can('manage_roles') && (isMe || outranks) && roles.length,
  );
  let roleIds = $state(untrack(() => chat.people.get(opened.id)?.role_ids ?? []));
  let newPassword = $state('');

  let status = $derived.by(() => {
    if (!member) return 'Not on this server any more';
    const kind = member.is_owner ? 'Owner' : member.is_guest ? 'Guest' : 'Member';
    return `${kind}, ${member.is_online ? 'online' : 'offline'}`;
  });

  function saveRoles(event) {
    event.preventDefault();
    feedback.attempt(
      () => chat.request('PUT', `/api/members/${opened.id}/roles`, { role_ids: roleIds }),
      'Roles saved',
    );
  }

  async function act(question, task, success) {
    if (!(await feedback.confirm(question))) return;
    if (await feedback.attempt(task, success)) onclose();
  }

  const kick = () =>
    act(
      {
        title: `Remove ${opened.username}?`,
        text: 'They are signed out and lose their roles, but may join again the usual way.',
        action: 'Remove',
      },
      () => chat.request('POST', `/api/members/${opened.id}/kick`),
      `${opened.username} was removed`,
    );

  const ban = () =>
    act(
      {
        title: `Ban ${opened.username}?`,
        text: opened.is_guest
          ? 'This guest is signed out for good. They could still join as a new guest, unless the server is invite-only.'
          : 'They are signed out and cannot come back until someone lifts the ban in the settings.',
        action: 'Ban',
      },
      () => chat.request('PUT', `/api/bans/${opened.id}`, {}),
      `${opened.username} was banned`,
    );

  async function resetPassword() {
    const isSure = await feedback.confirm({
      title: `Reset the password of ${opened.username}?`,
      text: 'They are signed out everywhere. You get a new password to pass on to them.',
      action: 'Reset password',
    });
    if (!isSure) return;
    await feedback.attempt(async () => {
      const path = `/api/members/${opened.id}/password-reset`;
      newPassword = (await chat.request('POST', path)).password;
    });
  }
</script>

<Dialog title={member?.username ?? opened.username} {onclose}>
  <div class="sections">
    <div class="person">
      <Avatar person={member ?? opened} size={72} />
      <p>
        {status}
        {#if own.length}<small>{own.map((role) => role.name).join(', ')}</small>{/if}
      </p>
    </div>

    {#if canSetRoles}
      <form onsubmit={saveRoles}>
        <h3>Roles</h3>
        {#each roles as role (role.id)}
          <label class="check">
            <input
              type="checkbox"
              value={role.id}
              bind:group={roleIds}
              disabled={role.position >= chat.me.rank}
            />
            <span>{role.name}</span>
          </label>
        {/each}
        <button class="button primary">Save roles</button>
      </form>
    {/if}

    {#if newPassword}
      <label class="field" role="status">
        <span>New password</span>
        <input class="input" readonly value={newPassword} onfocus={(event) => event.currentTarget.select()} />
        <small>Shown only once. Ask them to change it after signing in.</small>
      </label>
    {/if}

    {#if outranks}
      <div class="actions">
        {#if chat.can('administrator') && !member.is_guest}
          <button type="button" class="button" onclick={resetPassword}>Reset password</button>
        {/if}
        {#if chat.can('kick_members')}
          <button type="button" class="button" onclick={kick}>Remove</button>
        {/if}
        {#if chat.can('ban_members')}
          <button type="button" class="button danger" onclick={ban}>Ban</button>
        {/if}
      </div>
    {/if}
  </div>
</Dialog>

<style>
  .sections {
    display: grid;
    gap: var(--space-5);
  }

  .person {
    display: flex;
    align-items: center;
    gap: var(--space-4);
  }

  small {
    display: block;
    color: var(--text-soft);
  }

  h3 {
    font-size: 1rem;
  }

  form .button {
    margin-top: var(--space-2);
  }
</style>
