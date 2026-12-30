<script>
  import { formatSize } from '../lib/text.js';
  import Icon from '../ui/Icon.svelte';

  let { attachments } = $props();

  const isPicture = ({ mime_type: type }) => /^image\/(png|jpeg|gif|webp)$/.test(type);
</script>

{#each attachments as attachment (attachment.attachment_id ?? attachment.upload_id)}
  {#if isPicture(attachment) && attachment.thumbnails_ready}
    <a class="picture" href={attachment.file_url} target="_blank" rel="noopener">
      <img src={attachment.thumbnails['512']} alt={attachment.filename} loading="lazy" />
    </a>
  {:else if isPicture(attachment)}
    <p class="picture preparing">
      <Icon name="file" />{attachment.filename}
      <small>Preparing the preview</small>
    </p>
  {:else if attachment.file_url}
    <a class="file" href={attachment.file_url} download={attachment.filename}>
      <Icon name="file" />
      <span class="name">{attachment.filename}</span>
      <small>{formatSize(attachment.size_bytes)}</small>
    </a>
  {:else}
    <p class="file"><Icon name="file" /><span class="name">{attachment.filename}</span></p>
  {/if}
{/each}

<style>
  /* A fixed height, so nothing moves when the picture arrives. */
  .picture {
    display: block;
    width: fit-content;
    max-width: 100%;
    height: 240px;
    margin: var(--space-1) 0;
  }

  img {
    display: block;
    max-width: 100%;
    height: 100%;
    border-radius: var(--radius);
    object-fit: contain;
    object-position: left;
  }

  .preparing {
    display: grid;
    place-content: center;
    justify-items: center;
    width: 320px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    color: var(--text-soft);
    overflow-wrap: anywhere;
  }

  .file {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    width: fit-content;
    max-width: 100%;
    min-height: 44px;
    margin: var(--space-1) 0;
    padding: 0 var(--space-3);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    color: var(--text);
    text-decoration: none;
  }

  a.file:hover {
    background: var(--hover);
  }

  .name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    flex: none;
    color: var(--text-soft);
  }
</style>
