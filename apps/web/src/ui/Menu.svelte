<script>
  import Icon from './Icon.svelte';
  import Popup from './Popup.svelte';

  /**
   * @type {{
   *   label: string,
   *   items: { label: string, icon: string, run: () => void, isDanger?: boolean }[],
   *   buttonClass?: string,
   *   button?: any,
   * }}
   */
  let { label, items, buttonClass, button = more } = $props();

  let popup;

  const KEYS = {
    ArrowDown: (index, count) => (index + 1) % count,
    ArrowUp: (index, count) => (index - 1 + count) % count,
    Home: () => 0,
    End: (_index, count) => count - 1,
  };

  function handleKey(event) {
    const entries = [...event.currentTarget.children];
    const index = entries.indexOf(document.activeElement);
    let next = KEYS[event.key]?.(index, entries.length);
    if (next === undefined && event.key.length === 1) {
      const letter = event.key.toLowerCase();
      next = items.findIndex((item) => item.label.toLowerCase().startsWith(letter));
    }
    if (next === undefined || next < 0) return;
    event.preventDefault();
    entries[next].focus();
  }

  function choose(item) {
    popup.close();
    item.run();
  }
</script>

{#snippet more()}<Icon name="more" />{/snippet}

<Popup
  bind:this={popup}
  {label}
  {buttonClass}
  {button}
  role="menu"
  onopen={(element) => element.querySelector('[role=menuitem]')?.focus()}
>
  <!-- The entries take the focus; this only listens for the keys they share. -->
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div onkeydown={handleKey}>
    {#each items as item (item.label)}
      <button
        type="button"
        role="menuitem"
        tabindex="-1"
        class:danger={item.isDanger}
        onclick={() => choose(item)}
      >
        <Icon name={item.icon} size={18} />{item.label}
      </button>
    {/each}
  </div>
</Popup>

<style>
  button {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    min-width: 180px;
    min-height: var(--control);
    padding: 0 var(--space-3);
    border: 0;
    border-radius: var(--radius);
    background: transparent;
    text-align: left;
  }

  button:hover,
  button:focus-visible {
    background: var(--hover);
  }

  button:focus-visible {
    outline-offset: -2px;
  }

  .danger {
    color: var(--danger);
  }
</style>
