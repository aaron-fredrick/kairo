<script>
  import { untrack } from 'svelte';
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';

  let { message, onclose } = $props();

  let content = $state(untrack(() => message.content));
  let isSaving = $state(false);

  function start(element) {
    element.focus();
    element.setSelectionRange(content.length, content.length);
    element.form.scrollIntoView({ block: 'nearest' });
  }

  async function save(event) {
    event.preventDefault();
    if (content === message.content) {
      onclose();
      return;
    }
    isSaving = true;
    if (await feedback.attempt(() => chat.editMessage(message, content))) onclose();
    isSaving = false;
  }

  function handleKey(event) {
    if (event.key === 'Escape') {
      event.preventDefault();
      onclose();
    } else if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) save(event);
  }
</script>

<form onsubmit={save}>
  <textarea
    class="input"
    aria-label="Edit message"
    maxlength="4000"
    rows="2"
    bind:value={content}
    onkeydown={handleKey}
    {@attach start}
  ></textarea>
  <div class="actions">
    <button class="button primary" disabled={isSaving}>Save</button>
    <button type="button" class="button" onclick={onclose}>Cancel</button>
  </div>
</form>

<style>
  form {
    display: grid;
    gap: var(--space-2);
    max-width: 75ch;
    padding: var(--space-1) 0 var(--space-2);
  }

  textarea {
    max-height: 40vh;
    resize: vertical;
    field-sizing: content;
  }
</style>
