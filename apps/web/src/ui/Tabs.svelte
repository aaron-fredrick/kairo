<script>
  /** @type {{ label: string, names: string[], chosen: string }} */
  let { label, names, chosen = $bindable() } = $props();
</script>

<nav aria-label={label}>
  {#each names as name (name)}
    <button
      type="button"
      aria-current={name === chosen ? 'page' : undefined}
      onclick={() => (chosen = name)}
    >
      {name}
    </button>
  {/each}
</nav>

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
