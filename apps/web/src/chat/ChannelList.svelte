<script>
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';
  import Avatar from '../ui/Avatar.svelte';
  import Icon from '../ui/Icon.svelte';
  import Menu from '../ui/Menu.svelte';

  let { open, onpicked } = $props();

  let canManage = $derived(chat.can('manage_channels'));
  let groups = $derived(
    [{ id: null, name: null }, ...chat.categories].map((category) => ({
      ...category,
      rooms: chat.rooms.filter((room) => room.category_id === category.id),
    })),
  );
  let hasSettings = $derived(
    ['manage_server', 'manage_roles', 'ban_members'].some((permission) => chat.can(permission)),
  );
  let serverItems = $derived(
    [
      canManage && { label: 'New channel', icon: 'plus', run: () => open('channel') },
      canManage && { label: 'New category', icon: 'folder', run: () => open('category') },
      chat.can('administrator') && { label: 'Dashboard', icon: 'chart', run: () => open('dashboard') },
      hasSettings && { label: 'Server settings', icon: 'settings', run: () => open('settings') },
    ].filter(Boolean),
  );

  function pick(room) {
    chat.openRoom(room.id);
    onpicked();
  }

  // -- Order: moving a channel past the end of its category puts it into the next one. --

  const saveLayout = (layout) =>
    feedback.attempt(() =>
      chat.request('PUT', '/api/layout', {
        layout: layout.map(({ id, rooms }) => ({
          category_id: id,
          room_ids: rooms.map((room) => room.id),
        })),
      }),
    );

  function moveRoom(room, step) {
    const layout = groups.map((group) => ({ ...group, rooms: [...group.rooms] }));
    const from = layout.findIndex((group) => group.rooms.some(({ id }) => id === room.id));
    const index = layout[from].rooms.findIndex(({ id }) => id === room.id);
    const [moved] = layout[from].rooms.splice(index, 1);
    const target = index + step;
    if (target >= 0 && target <= layout[from].rooms.length) {
      layout[from].rooms.splice(target, 0, moved);
    } else {
      const next = layout[from + step];
      if (!next) return;
      next.rooms.splice(step > 0 ? 0 : next.rooms.length, 0, moved);
    }
    saveLayout(layout);
  }

  function moveCategory(category, step) {
    const [loose, ...others] = groups;
    const index = others.findIndex(({ id }) => id === category.id);
    const target = index + step;
    if (target < 0 || target >= others.length) return;
    [others[index], others[target]] = [others[target], others[index]];
    saveLayout([loose, ...others]);
  }

  const roomItems = (room) => [
    { label: 'Edit channel', icon: 'edit', run: () => open('channel', { room }) },
    { label: 'Move up', icon: 'up', run: () => moveRoom(room, -1) },
    { label: 'Move down', icon: 'down', run: () => moveRoom(room, 1) },
    { label: 'Delete channel', icon: 'trash', isDanger: true, run: () => deleteRoom(room) },
  ];

  const categoryItems = (category) => [
    {
      label: 'New channel here',
      icon: 'plus',
      run: () => open('channel', { categoryId: category.id }),
    },
    { label: 'Rename category', icon: 'edit', run: () => open('category', { category }) },
    { label: 'Move up', icon: 'up', run: () => moveCategory(category, -1) },
    { label: 'Move down', icon: 'down', run: () => moveCategory(category, 1) },
    { label: 'Delete category', icon: 'trash', isDanger: true, run: () => deleteCategory(category) },
  ];

  async function deleteRoom(room) {
    const isSure = await feedback.confirm({
      title: `Delete ${room.name}?`,
      text: 'Every message and file in it is deleted for everyone. This cannot be undone.',
      action: 'Delete channel',
    });
    if (isSure) feedback.attempt(() => chat.request('DELETE', `/api/rooms/${room.id}`));
  }

  async function deleteCategory(category) {
    const isSure = await feedback.confirm({
      title: `Delete ${category.name}?`,
      text: 'Its channels stay, outside any category.',
      action: 'Delete category',
    });
    if (isSure) feedback.attempt(() => chat.request('DELETE', `/api/categories/${category.id}`));
  }
</script>

<div class="panel">
  <div class="server">
    <h2>{chat.settings.name}</h2>
    {#if serverItems.length}
      <Menu label="Manage server" items={serverItems}>
        {#snippet button()}<Icon name="chevron" />{/snippet}
      </Menu>
    {/if}
  </div>

  <nav aria-label="Channels">
    {#each groups as group (group.id)}
      {#if group.name}
        <div class="category">
          <h3>{group.name}</h3>
          {#if canManage}
            <Menu label="Manage {group.name}" items={categoryItems(group)} />
          {/if}
        </div>
      {/if}
      <ul>
        {#each group.rooms as room (room.id)}
          {@const isOpen = room.id === chat.roomId}
          {@const isUnread = room.is_unread && !isOpen}
          <li class:open={isOpen} class:unread={isUnread}>
            <button
              type="button"
              class="channel"
              aria-current={isOpen ? 'page' : undefined}
              onclick={() => pick(room)}
            >
              <Icon name={room.is_private ? 'lock' : 'hash'} size={18} />
              <span class="name">{room.name}</span>
              {#if isUnread}
                <span class="mark"></span><span class="visually-hidden">New messages</span>
              {/if}
            </button>
            {#if canManage}
              <span class="manage"><Menu label="Manage {room.name}" items={roomItems(room)} /></span>
            {/if}
          </li>
        {/each}
      </ul>
    {/each}
  </nav>

  {#if chat.can('create_invites')}
    <button type="button" class="button invite" onclick={() => open('invite')}>
      <Icon name="invite" size={18} />Invite people
    </button>
  {/if}

  <button type="button" class="me" onclick={() => open('account')} aria-label="Your account">
    <Avatar person={{ ...chat.me, is_online: chat.isConnected }} showsPresence />
    <span class="who">
      <strong>{chat.me.username}</strong>
      <small>{chat.me.is_guest ? 'Guest. Create an account' : 'Your account'}</small>
    </span>
  </button>
</div>

<style>
  .panel {
    display: flex;
    flex-direction: column;
    height: 100%;
    padding-bottom: env(safe-area-inset-bottom);
  }

  .server {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
    min-height: 56px;
    padding: 6px var(--space-2) 6px var(--space-4);
  }

  h2 {
    font-size: 1rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  nav {
    flex: 1;
    min-height: 0;
    padding: 0 var(--space-2) var(--space-4);
    overflow-y: auto;
  }

  .category {
    display: flex;
    align-items: center;
    justify-content: space-between;
    min-height: var(--control);
    margin-top: var(--space-2);
    padding-left: var(--space-2);
  }

  h3 {
    overflow: hidden;
    color: var(--text-soft);
    font-size: var(--text-s);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  li {
    display: flex;
    align-items: center;
    border-radius: var(--radius);
  }

  li:hover {
    background: var(--hover);
  }

  li.open {
    background: var(--hover);
    color: var(--text);
  }

  .channel {
    display: flex;
    flex: 1;
    align-items: center;
    gap: var(--space-2);
    min-width: 0;
    min-height: var(--control);
    padding: 0 var(--space-2);
    border: 0;
    border-radius: var(--radius);
    background: transparent;
    color: var(--text-soft);
    text-align: left;
  }

  .open .channel,
  .unread .channel {
    color: var(--text);
  }

  .open .channel,
  .unread .name {
    font-weight: 650;
  }

  .name {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .mark {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--accent);
  }

  @media (hover: hover) {
    .manage {
      opacity: 0;
    }

    li:hover .manage,
    .manage:focus-within,
    .manage:has(:global(:popover-open)) {
      opacity: 1;
    }
  }

  .invite {
    margin: var(--space-2) var(--space-3);
  }

  .me {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    min-height: 60px;
    padding: var(--space-2) var(--space-4);
    border: 0;
    border-top: 1px solid var(--line);
    background: transparent;
    text-align: left;
  }

  .me:hover {
    background: var(--hover);
  }

  .me:focus-visible {
    outline-offset: -2px;
  }

  .who {
    display: grid;
    min-width: 0;
    line-height: 1.3;
  }

  .who > * {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .who small {
    color: var(--text-soft);
    font-size: var(--text-s);
  }
</style>
