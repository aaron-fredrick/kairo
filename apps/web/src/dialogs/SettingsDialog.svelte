<script>
  import { chat } from '../state/chat.svelte.js';
  import Dialog from '../ui/Dialog.svelte';
  import BanSettings from './BanSettings.svelte';
  import RoleSettings from './RoleSettings.svelte';
  import ServerSettings from './ServerSettings.svelte';

  let { onclose } = $props();

  const PAGES = [
    { name: 'Server', permission: 'manage_server', content: ServerSettings },
    { name: 'Roles', permission: 'manage_roles', content: RoleSettings },
    { name: 'Bans', permission: 'ban_members', content: BanSettings },
  ];

  let pages = $derived(PAGES.filter((page) => chat.can(page.permission)));
  let chosen = $state(null);
  let page = $derived(pages.find(({ name }) => name === chosen) ?? pages[0]);
</script>

<Dialog title="Settings" size="large" {onclose}>
  <nav aria-label="Settings">
    {#each pages as { name } (name)}
      <button
        type="button"
        aria-current={name === page.name ? 'page' : undefined}
        onclick={() => (chosen = name)}
      >
        {name}
      </button>
    {/each}
  </nav>
  {#if page}<page.content />{/if}
</Dialog>

<style>
  nav {
    display: flex;
    gap: var(--space-4);
    margin-bottom: var(--space-4);
    border-bottom: 1px solid var(--line);
  }

  button {
    min-height: 44px;
    margin-bottom: -1px;
    padding: 0;
    border: 0;
    border-bottom: 2px solid transparent;
    background: none;
    color: var(--text-soft);
    font-weight: 600;
  }

  button[aria-current] {
    border-color: var(--accent);
    color: var(--text);
  }
</style>
