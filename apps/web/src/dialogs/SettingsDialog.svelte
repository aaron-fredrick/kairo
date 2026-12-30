<script>
  import { untrack } from 'svelte';
  import { chat } from '../state/chat.svelte.js';
  import Dialog from '../ui/Dialog.svelte';
  import Tabs from '../ui/Tabs.svelte';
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
  let chosen = $state(untrack(() => pages[0]?.name));
  // A role can change while the dialog is open, and take the chosen page away.
  let page = $derived(pages.find(({ name }) => name === chosen) ?? pages[0]);
</script>

<Dialog title="Settings" size="large" {onclose}>
  <Tabs
    label="Settings"
    names={pages.map(({ name }) => name)}
    bind:chosen={() => page?.name, (name) => (chosen = name)}
  />
  {#if page}<page.content />{/if}
</Dialog>
