<script>
  import Dialog from '../ui/Dialog.svelte';

  let { question } = $props();
</script>

<Dialog title={question.title} onclose={() => question.answer(false)}>
  <div class="form">
    <p>{question.text}</p>
    <div class="actions">
      <button type="button" class="button danger" onclick={() => question.answer(true)}>
        {question.action}
      </button>
      <button type="button" class="button" onclick={() => question.answer(false)}>Cancel</button>
    </div>
  </div>
</Dialog>
