<script>
  import { parseMessage } from '../lib/text.js';
  import { formatClock, formatFull } from '../lib/time.js';
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';
  import Avatar from '../ui/Avatar.svelte';
  import EmojiPicker from '../ui/EmojiPicker.svelte';
  import Menu from '../ui/Menu.svelte';
  import Attachments from './Attachments.svelte';
  import MessageEditor from './MessageEditor.svelte';

  let { message, isFollowing, isEditing, setEditing, openMember } = $props();

  let sender = $derived(chat.describe(message.sender));
  let isOwn = $derived(message.sender.id === chat.me.id);
  let canReact = $derived(chat.can('add_reactions'));
  let items = $derived(
    [
      message.content && { label: 'Copy text', icon: 'copy', run: copy },
      isOwn && { label: 'Edit message', icon: 'edit', run: () => setEditing(true) },
      (isOwn || chat.can('manage_messages')) && {
        label: 'Delete message',
        icon: 'trash',
        isDanger: true,
        run: remove,
      },
    ].filter(Boolean),
  );

  function copy() {
    feedback.attempt(async () => {
      // Browsers offer the clipboard only over HTTPS and on localhost.
      if (!navigator.clipboard) throw new Error('Copying needs a secure (HTTPS) connection');
      await navigator.clipboard.writeText(message.content);
    }, 'Copied');
  }

  async function remove() {
    const isSure = await feedback.confirm({
      title: 'Delete this message?',
      text: 'It disappears for everyone. This cannot be undone.',
      action: 'Delete message',
    });
    if (isSure) feedback.attempt(() => chat.deleteMessage(message));
  }

  const react = (emoji) => feedback.attempt(() => chat.toggleReaction(message, emoji));

  const nameOf = (id) =>
    id === chat.me.id ? 'you' : (chat.people.get(id)?.username ?? 'someone who left');
</script>

<article
  id="message-{message.id}"
  tabindex="-1"
  class:following={isFollowing}
  class:pending={message.isPending && !message.problem}
  class:target={chat.target?.id === message.id}
>
  <time datetime={message.created_at} title={formatFull(message.created_at)}>
    {formatClock(message.created_at)}
  </time>
  <div class="body">
    {#if isFollowing}
      <span class="visually-hidden">{sender.username}</span>
    {:else}
      <button type="button" class="sender" onclick={() => openMember(sender)}>
        <Avatar person={sender} size={22} /><strong>{sender.username}</strong>
      </button>
    {/if}

    {#if isEditing}
      <MessageEditor {message} onclose={() => setEditing(false)} />
    {:else if message.content}
      <!-- On one line, because spaces in the text are kept as they are. -->
      <p class="text">{#each parseMessage(message.content) as part, index (index)}{#if part.kind === 'link'}<a href={part.text} target="_blank" rel="noopener noreferrer">{part.text}</a>{:else if part.kind === 'text'}{part.text}{:else}<code class={part.kind}>{part.text}</code>{/if}{/each}{#if message.edited_at}<small class="edited" title={formatFull(message.edited_at)}>(edited)</small>{/if}</p>
    {/if}

    <Attachments attachments={message.attachments} />

    {#if message.reactions.length}
      <ul class="reactions" aria-label="Reactions">
        {#each message.reactions as { emoji, user_ids: userIds } (emoji)}
          {@const isMine = userIds.includes(chat.me.id)}
          <li>
            <button
              type="button"
              aria-pressed={isMine}
              title={userIds.map(nameOf).join(', ')}
              disabled={!canReact && !isMine}
              onclick={() => react(emoji)}
            >
              <span>{emoji}</span><span class="count">{userIds.length}</span>
            </button>
          </li>
        {/each}
      </ul>
    {/if}

    {#if message.problem}
      <p class="failed" role="alert">
        Not sent. {message.problem}.
        <button type="button" onclick={() => chat.timeline.discard(message.nonce)}>Remove</button>
      </p>
    {:else if message.isPending && !chat.isConnected}
      <small class="waiting">Waiting for the connection</small>
    {/if}
  </div>

  {#if !message.isPending && !isEditing}
    <div class="tools">
      {#if canReact}<EmojiPicker label="React" onpick={react} />{/if}
      {#if items.length}<Menu label="More actions" {items} />{/if}
    </div>
  {/if}
</article>

<style>
  article {
    position: relative;
    display: grid;
    grid-template-columns: var(--rail) minmax(0, 1fr);
    padding: var(--space-2) var(--space-4) 2px 0;
  }

  article.following {
    padding-top: 1px;
  }

  article:focus {
    outline: none;
  }

  article.target {
    background: var(--accent-wash);
  }

  time {
    padding-right: 10px;
    color: var(--text-soft);
    font-size: 0.75rem;
    font-variant-numeric: tabular-nums;
    line-height: 26px;
    text-align: right;
  }

  .following time {
    line-height: 22px;
    opacity: 0;
  }

  .body {
    min-width: 0;
    padding-left: var(--space-4);
  }

  .pending .text {
    color: var(--text-soft);
  }

  .sender {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    max-width: 100%;
    min-height: 26px;
    padding: 0;
    border: 0;
    background: none;
  }

  .sender strong {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .sender:hover strong {
    text-decoration: underline;
  }

  .text {
    max-width: 75ch;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }

  .text small,
  .waiting {
    color: var(--text-faint);
    font-size: 0.75rem;
  }

  .edited {
    margin-left: 6px;
  }

  code {
    border-radius: 4px;
    background: var(--hover);
    font: 0.875em / 1.5 ui-monospace, 'Cascadia Code', Consolas, monospace;
  }

  code.code {
    padding: 1px 5px;
  }

  code.block {
    display: block;
    margin: var(--space-1) 0;
    padding: var(--space-2) var(--space-3);
    overflow-x: auto;
    overflow-wrap: normal;
    white-space: pre;
  }

  .reactions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1);
    padding: var(--space-1) 0;
  }

  .reactions button {
    display: flex;
    align-items: center;
    gap: 6px;
    min-height: 28px;
    padding: 0 var(--space-2);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: transparent;
  }

  .reactions button[aria-pressed='true'] {
    border-color: var(--accent);
    background: var(--accent-wash);
  }

  .count {
    font-size: var(--text-s);
    font-variant-numeric: tabular-nums;
  }

  .failed {
    color: var(--danger);
    font-size: var(--text-s);
  }

  .failed button {
    min-height: 28px;
    padding: 0 var(--space-1);
    border: 0;
    background: none;
    text-decoration: underline;
  }

  .tools {
    position: absolute;
    top: -14px;
    right: var(--space-4);
    display: flex;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--raised);
    /* Transparent rather than hidden, so keyboards and screen readers still reach it. */
    opacity: 0;
    pointer-events: none;
  }

  .tools:focus-within,
  .tools:has(:global(:popover-open)) {
    z-index: 1;
    opacity: 1;
    pointer-events: auto;
  }

  @media (hover: hover) {
    article:hover:not(.target) {
      background: color-mix(in srgb, var(--hover) 45%, transparent);
    }

    article:hover time,
    article:focus-within time {
      opacity: 1;
    }

    article:hover .tools {
      z-index: 1;
      opacity: 1;
      pointer-events: auto;
    }
  }

  /* Touch: tapping a message focuses it, which shows what can be done with it. */
  @media not all and (hover: hover) {
    article:focus-within {
      background: var(--hover);
    }

    article:focus-within time {
      opacity: 1;
    }

    article:focus-within .tools {
      z-index: 1;
      opacity: 1;
      pointer-events: auto;
    }

    .tools {
      top: -20px;
    }

    .reactions button {
      min-height: 36px;
    }
  }
</style>
