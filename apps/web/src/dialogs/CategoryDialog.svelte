<script>
  import { untrack } from 'svelte';
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';
  import Dialog from '../ui/Dialog.svelte';

  let { category = null, onclose } = $props();

  let name = $state(untrack(() => category?.name ?? ''));

  async function save(event) {
    event.preventDefault();
    const path = category ? `/api/categories/${category.id}` : '/api/categories';
    const task = () => chat.request(category ? 'PUT' : 'POST', path, { name });
    if (await feedback.attempt(task)) onclose();
  }
</script>

<Dialog title={category ? 'Rename category' : 'New category'} {onclose}>
  <form class="form" onsubmit={save}>
    <label class="field">
      <span>Name</span>
      <input class="input" bind:value={name} required maxlength="50" />
    </label>
    <div class="actions">
      <button class="button primary">{category ? 'Save' : 'Create category'}</button>
      <button type="button" class="button" onclick={onclose}>Cancel</button>
    </div>
  </form>
</Dialog>
