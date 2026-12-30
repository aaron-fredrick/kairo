<script module>
  /** What was typed but not sent, by channel. */
  const drafts = new Map();
</script>

<script>
  import { onDestroy, untrack } from 'svelte';
  import { uploadFile } from '../lib/api.js';
  import { chat } from '../state/chat.svelte.js';
  import EmojiPicker from '../ui/EmojiPicker.svelte';
  import Icon from '../ui/Icon.svelte';

  const roomId = untrack(() => chat.roomId);
  const MAX_FILES = 10;
  // On a phone, Enter starts a new line, as everywhere else there.
  const hasKeyboard = window.matchMedia('(hover: hover)').matches;

  let content = $state(drafts.get(roomId) ?? '');
  /** @type {{ key: number, filename: string, progress: number, upload_id?: string, problem?: string, cancel: () => void }[]} */
  let files = $state([]);
  let field = $state();
  let picker = $state();
  let nextKey = 0;
  let isDropping = $state(false);

  let canSend = $derived(chat.can('send_messages'));
  let canAttach = $derived(chat.can('attach_files'));
  let isUploading = $derived(files.some((file) => !file.upload_id && !file.problem));
  let isReady = $derived(
    !isUploading && (content.trim() !== '' || files.some((file) => file.upload_id)),
  );

  onDestroy(() => {
    drafts.set(roomId, content);
    for (const file of files) file.cancel();
  });

  function submit(event) {
    event?.preventDefault();
    if (!isReady) return;
    const attachments = files
      .filter((file) => file.upload_id)
      .map(({ upload_id, filename }) => ({ upload_id, filename, mime_type: '' }));
    chat.sendMessage(content, attachments).catch(() => {});
    content = '';
    files = [];
    field.focus();
  }

  function handleKey(event) {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && hasKeyboard) {
      submit(event);
    } else if (event.key === 'ArrowUp' && content === '') {
      event.preventDefault();
      document.dispatchEvent(new CustomEvent('editlast'));
    }
  }

  function addFiles(list) {
    if (!canAttach) return;
    for (const file of [...list].slice(0, MAX_FILES - files.length)) startUpload(file);
  }

  function startUpload(file) {
    const key = (nextKey += 1);
    const update = (changes) => {
      const entry = files.find((other) => other.key === key);
      if (entry) Object.assign(entry, changes);
    };
    const { done, cancel } = uploadFile(file, (progress) => update({ progress }));
    files.push({ key, filename: file.name, progress: 0, cancel });
    done.then(
      ({ upload_id }) => update({ upload_id }),
      (error) => update({ problem: error.message }),
    );
  }

  function removeFile(file) {
    file.cancel();
    files = files.filter(({ key }) => key !== file.key);
  }

  function handlePaste(event) {
    if (event.clipboardData.files.length === 0) return;
    event.preventDefault();
    addFiles(event.clipboardData.files);
  }

  function insert(emoji) {
    const { selectionStart: start, selectionEnd: end } = field;
    content = content.slice(0, start) + emoji + content.slice(end);
    field.focus();
  }

  const isFileDrag = (event) => canAttach && event.dataTransfer?.types.includes('Files');
</script>

<svelte:window
  ondragover={(event) => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    isDropping = true;
  }}
  ondragleave={(event) => {
    if (!event.relatedTarget) isDropping = false;
  }}
  ondrop={(event) => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    isDropping = false;
    addFiles(event.dataTransfer.files);
  }}
/>

{#if canSend}
  <form onsubmit={submit} class:dropping={isDropping}>
    {#if isDropping}<p class="hint">Drop the files to add them</p>{/if}
    {#if files.length}
      <ul class="files" aria-label="Files to send">
        {#each files as file (file.key)}
          <li>
            <Icon name="file" size={18} />
            <span class="name">{file.filename}</span>
            {#if file.problem}<span class="problem" role="alert">{file.problem}</span>
            {:else if !file.upload_id}
              <progress max="100" value={file.progress} aria-label="Uploading {file.filename}"
              ></progress>
            {/if}
            <button
              type="button"
              class="icon-button"
              aria-label="Remove {file.filename}"
              onclick={() => removeFile(file)}
            >
              <Icon name="close" size={18} />
            </button>
          </li>
        {/each}
      </ul>
    {/if}
    <div class="row">
      {#if canAttach}
        <button
          type="button"
          class="icon-button"
          aria-label="Attach files"
          title="Attach files"
          onclick={() => picker.click()}
        >
          <Icon name="clip" />
        </button>
        <input
          bind:this={picker}
          type="file"
          multiple
          hidden
          onchange={() => {
            addFiles(picker.files);
            picker.value = '';
          }}
        />
      {/if}
      <textarea
        id="composer"
        bind:this={field}
        bind:value={content}
        rows="1"
        maxlength="4000"
        placeholder="Message {chat.room?.name}"
        aria-label="Message {chat.room?.name}"
        onkeydown={handleKey}
        oninput={() => content && chat.noteTyping()}
        onpaste={handlePaste}
        {@attach (element) => hasKeyboard && element.focus()}
      ></textarea>
      <EmojiPicker label="Insert an emoji" onpick={insert} />
      <button class="icon-button send" aria-label="Send" title="Send" disabled={!isReady}>
        <Icon name="send" />
      </button>
    </div>
  </form>
{:else}
  <p class="closed">You can read this channel, but your roles do not allow writing.</p>
{/if}

<style>
  form {
    margin: 0 var(--space-4) calc(var(--space-4) + env(safe-area-inset-bottom));
    padding: var(--space-1);
    border: 1px solid var(--control-line);
    border-radius: 10px;
    background: var(--panel);
  }

  form:focus-within {
    border-color: var(--accent-text);
  }

  form.dropping {
    border-style: dashed;
    border-color: var(--accent-text);
  }

  form > .hint {
    padding: var(--space-2) var(--space-3);
  }

  .row {
    display: flex;
    align-items: flex-end;
  }

  textarea {
    flex: 1;
    min-width: 0;
    max-height: 35vh;
    padding: calc((var(--control) - 1.5em) / 2) var(--space-2);
    border: 0;
    outline: 0;
    background: transparent;
    resize: none;
    field-sizing: content;
  }

  /* Smaller text makes phones zoom in when typing starts. */
  @media (pointer: coarse) {
    textarea {
      font-size: 1rem;
    }
  }

  textarea::placeholder {
    color: var(--text-faint);
    opacity: 1;
  }

  .send:not(:disabled) {
    background: var(--accent);
    color: var(--on-accent);
  }

  .files li {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding-left: var(--space-2);
  }

  .name {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  progress {
    width: 120px;
    accent-color: var(--accent);
  }

  .closed {
    padding: var(--space-3) var(--space-4) calc(var(--space-4) + env(safe-area-inset-bottom))
      calc(var(--rail) + var(--space-4));
    color: var(--text-soft);
  }

  @media (max-width: 720px) {
    form {
      margin-inline: var(--space-2);
      margin-bottom: calc(var(--space-2) + env(safe-area-inset-bottom));
    }
  }
</style>
