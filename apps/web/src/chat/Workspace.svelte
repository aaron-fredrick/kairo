<script>
  import { tick } from 'svelte';
  import { chat } from '../state/chat.svelte.js';
  import AccountDialog from '../dialogs/AccountDialog.svelte';
  import CategoryDialog from '../dialogs/CategoryDialog.svelte';
  import ChannelDialog from '../dialogs/ChannelDialog.svelte';
  import DashboardDialog from '../dialogs/DashboardDialog.svelte';
  import InviteDialog from '../dialogs/InviteDialog.svelte';
  import MemberDialog from '../dialogs/MemberDialog.svelte';
  import SettingsDialog from '../dialogs/SettingsDialog.svelte';
  import Icon from '../ui/Icon.svelte';
  import ChannelList from './ChannelList.svelte';
  import Composer from './Composer.svelte';
  import MemberList from './MemberList.svelte';
  import MessageList from './MessageList.svelte';
  import SearchPanel from './SearchPanel.svelte';

  const DIALOGS = {
    account: AccountDialog,
    category: CategoryDialog,
    channel: ChannelDialog,
    dashboard: DashboardDialog,
    invite: InviteDialog,
    member: MemberDialog,
    settings: SettingsDialog,
  };
  const wide = window.matchMedia('(min-width: 1000px)');

  let dialog = $state.raw(null);
  let isMenuOpen = $state(false);
  let menu = $state();
  let menuButton = $state();
  /** @type {'members' | 'search' | null} */
  let side = $state(wide.matches ? 'members' : null);
  let isOffline = $state(false);

  // A short interruption is not worth mentioning.
  $effect(() => {
    if (chat.isConnected) {
      isOffline = false;
      return;
    }
    const timer = setTimeout(() => (isOffline = true), 1500);
    return () => clearTimeout(timer);
  });

  function open(name, details = {}) {
    dialog = { name, details };
  }

  // On a phone the channels cover the messages, so the focus goes along.
  async function setMenuOpen(isOpen) {
    isMenuOpen = isOpen;
    await tick();
    const target = isOpen ? menu.querySelector('[aria-current], button') : menuButton;
    target.focus();
  }

  function toggleSide(name) {
    side = side === name ? null : name;
  }

  function handleKey(event) {
    if (event.key === 'Escape' && !event.defaultPrevented && !dialog) {
      if (isMenuOpen) setMenuOpen(false);
      else if (!wide.matches) side = null;
    } else if (event.key.toLowerCase() === 'k' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      side = 'search';
    }
  }
</script>

<svelte:window onkeydown={handleKey} />

<div class="layout" class:has-side={side}>
  <div bind:this={menu} class="menu" class:open={isMenuOpen}>
    <ChannelList {open} onpicked={() => (isMenuOpen = false)} />
  </div>

  <main inert={isMenuOpen}>
    <header>
      <button
        bind:this={menuButton}
        type="button"
        class="icon-button menu-button"
        aria-label="Channels"
        aria-expanded={isMenuOpen}
        onclick={() => setMenuOpen(true)}
      >
        <Icon name="menu" />
        {#if chat.rooms.some((room) => room.is_unread && room.id !== chat.roomId)}
          <span class="unread-mark"></span><span class="visually-hidden">New messages</span>
        {/if}
      </button>
      {#if chat.room}
        <div class="heading">
          <h1>
            <Icon name={chat.room.is_private ? 'lock' : 'hash'} size={18} />
            <span>{chat.room.name}</span>
          </h1>
          {#if chat.room.description}<p>{chat.room.description}</p>{/if}
        </div>
      {/if}
      <button
        type="button"
        class="icon-button"
        aria-label="Search"
        title="Search (Ctrl+K)"
        aria-pressed={side === 'search'}
        onclick={() => toggleSide('search')}
      >
        <Icon name="search" />
      </button>
      <button
        type="button"
        class="icon-button"
        aria-label="Members"
        title="Members"
        aria-pressed={side === 'members'}
        onclick={() => toggleSide('members')}
      >
        <Icon name="people" />
      </button>
    </header>

    {#if isOffline}
      <p class="offline" role="status">
        Reconnecting. What you send now goes out once the connection is back.
      </p>
    {/if}

    {#if chat.room}
      {#key chat.roomId}
        <MessageList openMember={(member) => open('member', { member })} />
        <Composer />
      {/key}
    {:else}
      <div class="empty">
        <p>There are no channels you can see.</p>
        {#if chat.can('manage_channels')}
          <button class="button primary" onclick={() => open('channel')}>Create a channel</button>
        {/if}
      </div>
    {/if}
  </main>

  {#if side}
    <aside aria-label={side === 'search' ? 'Search' : 'Members'}>
      {#if side === 'search'}
        <SearchPanel onclose={() => (side = null)} onpicked={() => !wide.matches && (side = null)} />
      {:else}
        <MemberList
          onclose={() => (side = null)}
          openMember={(member) => open('member', { member })}
        />
      {/if}
    </aside>
  {/if}

  {#if isMenuOpen || side}
    <!-- Escape does the same for people without a pointer. -->
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
    <div
      class="shade"
      onclick={() => {
        isMenuOpen = false;
        side = null;
      }}
    ></div>
  {/if}
</div>

{#if dialog}
  {@const Content = DIALOGS[dialog.name]}
  <Content {...dialog.details} onclose={() => (dialog = null)} />
{/if}

<style>
  .layout {
    display: grid;
    grid-template-columns: 248px minmax(0, 1fr);
    height: 100dvh;
  }

  .layout.has-side {
    grid-template-columns: 248px minmax(0, 1fr) 256px;
  }

  .menu,
  aside {
    min-height: 0;
    background: var(--panel);
  }

  main {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
  }

  header {
    display: flex;
    align-items: center;
    gap: var(--space-1);
    min-height: 56px;
    padding: 6px var(--space-3) 6px var(--space-4);
    border-bottom: 1px solid var(--line);
  }

  .heading {
    display: flex;
    flex: 1;
    align-items: baseline;
    gap: var(--space-3);
    min-width: 0;
  }

  h1 {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    font-size: 1rem;
  }

  h1 span,
  .heading p {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .heading p {
    flex: 1;
    min-width: 0;
    color: var(--text-soft);
    font-size: var(--text-s);
  }

  .menu-button {
    position: relative;
    display: none;
  }

  .unread-mark {
    position: absolute;
    top: 8px;
    right: 8px;
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: var(--accent);
  }

  .offline {
    padding: var(--space-2) var(--space-4);
    background: var(--accent-wash);
    font-size: var(--text-s);
  }

  .empty {
    display: grid;
    flex: 1;
    place-content: center;
    justify-items: center;
    gap: var(--space-4);
  }

  .shade {
    display: none;
  }

  @media (max-width: 999px) {
    .layout.has-side {
      grid-template-columns: 248px minmax(0, 1fr);
    }

    aside,
    .layout .shade {
      position: fixed;
      inset: 0;
      z-index: 2;
      display: block;
    }

    aside {
      left: auto;
      z-index: 3;
      width: min(320px, 100vw - 48px);
      border-left: 1px solid var(--line);
      animation: from-right 180ms var(--ease);
    }

    .shade {
      background: rgb(12 10 7 / 0.6);
    }
  }

  @media (max-width: 720px) {
    .layout,
    .layout.has-side {
      grid-template-columns: minmax(0, 1fr);
    }

    header {
      padding-inline: var(--space-1);
    }

    .heading p {
      display: none;
    }

    .menu-button {
      display: inline-grid;
    }

    .menu {
      position: fixed;
      inset: 0 auto 0 0;
      z-index: 3;
      width: min(300px, 100vw - 48px);
      border-right: 1px solid var(--line);
      transform: translateX(-100%);
      visibility: hidden;
      transition: transform 150ms var(--ease), visibility 150ms;
    }

    .menu.open {
      transform: none;
      visibility: visible;
      transition-duration: 180ms;
    }
  }

  @keyframes from-right {
    from {
      transform: translateX(100%);
    }
  }
</style>
