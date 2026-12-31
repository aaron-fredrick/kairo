<script>
  import Icon from './Icon.svelte';

  /** @type {{ title: string, onclose: () => void, size?: 'small' | 'large', children: any }} */
  let { title, onclose, size = 'small', children } = $props();

  const id = $props.id();
  let dialog;
  let isShown = false;

  $effect(() => {
    dialog.showModal();
    isShown = true;
    return () => {
      isShown = false;
      // Without this, Safari leaves the page behind focused.
      dialog?.close();
    };
  });

  // Only a click that also began on the backdrop, not a text selection that ended there.
  let startedOutside = false;
</script>

<dialog
  bind:this={dialog}
  class={size}
  aria-labelledby={id}
  onclose={() => isShown && onclose()}
  onpointerdown={(event) => (startedOutside = event.target === dialog)}
  onclick={(event) => startedOutside && event.target === dialog && onclose()}
>
  <div class="frame">
    <header>
      <h2 {id}>{title}</h2>
      <button type="button" class="icon-button" aria-label="Close" onclick={onclose}>
        <Icon name="close" />
      </button>
    </header>
    <div class="body">{@render children()}</div>
  </div>
</dialog>

<style>
  dialog {
    width: min(440px, 100vw - 24px);
    max-width: none;
    max-height: calc(100dvh - 24px);
    padding: 0;
    border: 1px solid var(--line);
    border-radius: 10px;
    background: var(--panel);
    color: var(--text);
    animation: enter var(--quick) var(--ease);
  }

  dialog.large {
    width: min(760px, 100vw - 24px);
    height: min(640px, 100dvh - 24px);
  }

  dialog::backdrop {
    background: rgb(12 10 7 / 0.6);
  }

  .frame {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    max-height: calc(100dvh - 26px);
    height: 100%;
  }

  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
    padding: var(--space-3) var(--space-3) var(--space-3) var(--space-5);
  }

  h2 {
    font-size: var(--text-l);
    overflow-wrap: anywhere;
  }

  .body {
    padding: var(--space-1) var(--space-5) var(--space-5);
    overflow-y: auto;
    overscroll-behavior: contain;
  }

  @keyframes enter {
    from {
      opacity: 0;
      transform: scale(0.98);
    }
  }

  @media (max-width: 480px) {
    .body {
      padding-inline: var(--space-4);
    }

    header {
      padding-left: var(--space-4);
    }
  }
</style>
