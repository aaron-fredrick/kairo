<script>
  import { chat } from './state/chat.svelte.js';
  import { feedback } from './state/feedback.svelte.js';
  import ConfirmDialog from './dialogs/ConfirmDialog.svelte';
  import Welcome from './Welcome.svelte';
  import Workspace from './chat/Workspace.svelte';

  chat.start();

  let title = $derived(
    [chat.room?.name, chat.settings?.name ?? 'Kairo'].filter(Boolean).join(' | '),
  );
</script>

<svelte:head>
  <title>{chat.hasUnread ? `(new) ${title}` : title}</title>
</svelte:head>

<svelte:document onvisibilitychange={() => chat.markRead()} />

{#if chat.phase === 'ready'}
  <Workspace />
{:else if chat.phase === 'signed-out'}
  <Welcome />
{:else}
  <p class="loading" role="status">Connecting to the server…</p>
{/if}

{#if feedback.question}
  <ConfirmDialog question={feedback.question} />
{/if}

<!-- Always there, so screen readers notice when it gets a text. -->
<div class="toast-area" role="status">
  {#if feedback.toast}
    <p class="toast" class:problem={feedback.toast.isProblem}>{feedback.toast.text}</p>
  {/if}
</div>

<style>
  .loading {
    display: grid;
    place-items: center;
    height: 100%;
    color: var(--text-soft);
  }

  .toast-area {
    position: fixed;
    inset: auto 0 calc(88px + env(safe-area-inset-bottom)) 0;
    z-index: 10;
    display: grid;
    place-items: center;
    pointer-events: none;
  }

  .toast {
    max-width: min(480px, 100vw - 32px);
    padding: var(--space-2) var(--space-4);
    border: 1px solid var(--control-line);
    border-radius: var(--radius);
    background: var(--raised);
  }
</style>
