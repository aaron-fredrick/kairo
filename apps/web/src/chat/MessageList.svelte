<script>
  import { tick, untrack } from 'svelte';
  import { on } from 'svelte/events';
  import { formatDay, isSameDay } from '../lib/time.js';
  import { chat } from '../state/chat.svelte.js';
  import Icon from '../ui/Icon.svelte';
  import Message from './Message.svelte';

  let { openMember } = $props();

  const NEAR_END = 60;
  const NEAR_EDGE = 400;
  const GROUP_MS = 5 * 60 * 1000;
  // The list is made anew for every channel, so its timeline never changes.
  const timeline = untrack(() => chat.timeline);

  let scroller;
  let content;
  let isAtEnd = $state(true);
  let editingId = $state(null);

  let entries = $derived.by(() => {
    const pending = timeline.isAtPresent
      ? timeline.pending.map((message) => ({
          ...message,
          id: message.nonce,
          sender: chat.me,
          reactions: [],
          isPending: true,
        }))
      : [];
    let isAfterNew = false;
    return [...timeline.messages, ...pending].map((message, index, all) => {
      const previous = all[index - 1];
      const startsDay = !previous || !isSameDay(previous.created_at, message.created_at);
      const isNew = !message.isPending && chat.readUpTo !== null && message.id > chat.readUpTo;
      const startsNew = isNew && !isAfterNew;
      isAfterNew ||= isNew;
      const isFollowing =
        !startsDay &&
        !startsNew &&
        previous.sender.id === message.sender.id &&
        Date.parse(message.created_at) - Date.parse(previous.created_at) < GROUP_MS;
      return { message, startsDay, startsNew, isFollowing };
    });
  });

  let typingNames = $derived(
    timeline.typingIds.map((id) => chat.people.get(id)?.username).filter(Boolean),
  );

  function scrollToEnd() {
    scroller.scrollTop = scroller.scrollHeight;
  }

  // Keep the view where it is when messages appear above, and at the end when they appear below.
  let firstId;
  $effect.pre(() => {
    const newFirstId = entries[0]?.message.id;
    if (!scroller) return;
    const { scrollHeight, scrollTop } = scroller;
    const hasGrownAbove = firstId !== undefined && newFirstId !== firstId;
    firstId = newFirstId;
    tick().then(() => {
      if (!scroller) return;
      if (untrack(() => isAtEnd) && timeline.isAtPresent) scrollToEnd();
      else if (hasGrownAbove) scroller.scrollTop = scrollTop + scroller.scrollHeight - scrollHeight;
    });
  });

  // Pictures, the composer and the window change the height too.
  $effect(() => {
    const observer = new ResizeObserver(() => {
      if (untrack(() => isAtEnd) && timeline.isAtPresent) scrollToEnd();
    });
    observer.observe(content);
    observer.observe(scroller);
    return () => observer.disconnect();
  });

  $effect(() => {
    if (!chat.target) return;
    const { id } = chat.target;
    isAtEnd = false;
    tick().then(() => {
      const element = document.getElementById(`message-${id}`);
      element?.scrollIntoView({ block: 'center' });
      element?.focus({ preventScroll: true });
    });
  });

  function handleScroll() {
    const fromEnd = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
    isAtEnd = fromEnd < NEAR_END;
    chat.noteScroll(isAtEnd && timeline.isAtPresent);
    if (scroller.scrollTop < NEAR_EDGE) timeline.loadOlder().catch(() => {});
    if (fromEnd < NEAR_EDGE) timeline.loadNewer().catch(() => {});
  }

  async function returnToPresent() {
    if (!timeline.isAtPresent) await chat.reload();
    isAtEnd = true;
    await tick();
    scrollToEnd();
  }

  function setEditing(messageId) {
    editingId = messageId;
    if (messageId === null) document.getElementById('composer')?.focus();
  }

  function editLast() {
    const own = timeline.messages.findLast((message) => message.sender.id === chat.me.id);
    if (own) setEditing(own.id);
  }

  $effect(() => on(document, 'editlast', editLast));
</script>

<div class="area">
  <!-- Focusable, so the arrow keys can scroll it. -->
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div
    bind:this={scroller}
    class="scroller"
    tabindex="0"
    role="log"
    aria-label="Messages in {chat.room?.name}"
    aria-busy={timeline.isLoading}
    onscroll={handleScroll}
  >
    <div bind:this={content} class="content">
      {#if timeline.problem}
        <div class="notice" role="alert">
          <p>The messages could not be loaded. {timeline.problem}.</p>
          <button class="button" onclick={() => chat.reload()}>Try again</button>
        </div>
      {:else if timeline.isLoading && timeline.messages.length === 0}
        <p class="notice" role="status">Loading messages…</p>
      {:else if entries.length === 0}
        <div class="notice">
          <p><strong>Nothing has been said here yet.</strong></p>
          <p>{chat.can('send_messages') ? 'Write the first message below.' : ''}</p>
        </div>
      {:else if !timeline.hasOlder}
        <p class="notice beginning">This is where {chat.room?.name} begins.</p>
      {/if}

      {#each entries as { message, startsDay, startsNew, isFollowing } (message.nonce ?? message.id)}
        {#if startsDay}
          <h2 class="day"><span>{formatDay(message.created_at)}</span></h2>
        {/if}
        {#if startsNew}<p class="new"><span>New</span></p>{/if}
        <Message
          {message}
          {isFollowing}
          {openMember}
          isEditing={editingId === message.id}
          setEditing={(isEditing) => setEditing(isEditing ? message.id : null)}
        />
      {/each}
    </div>
  </div>

  {#if !isAtEnd || !timeline.isAtPresent}
    <button type="button" class="button to-end" onclick={returnToPresent}>
      <Icon name="down" size={18} />
      {chat.room?.is_unread ? 'New messages' : 'Latest messages'}
    </button>
  {/if}
</div>

<p class="typing" role="status">
  {#if typingNames.length > 3}Several people are typing
  {:else if typingNames.length}
    {typingNames.join(', ')} {typingNames.length === 1 ? 'is' : 'are'} typing
  {/if}
</p>

<style>
  .area {
    position: relative;
    display: flex;
    flex: 1;
    min-height: 0;
  }

  .scroller {
    flex: 1;
    overflow-y: auto;
    overscroll-behavior: contain;
    /* The position is kept by hand, the same way in every browser. */
    overflow-anchor: none;
  }

  .scroller:focus-visible {
    outline-offset: -2px;
  }

  /* Pushes the first messages of a channel down to the composer. */
  .content {
    display: flex;
    flex-direction: column;
    justify-content: flex-end;
    min-height: 100%;
    padding: var(--space-4) 0 var(--space-1);
    /* The rail: a line that the times stand on. */
    background: linear-gradient(var(--line), var(--line)) calc(var(--rail) - 1px) 0 / 1px 100%
      no-repeat;
  }

  .notice {
    display: grid;
    gap: var(--space-2);
    justify-items: start;
    padding: var(--space-4) var(--space-4) var(--space-4) calc(var(--rail) + var(--space-4));
    color: var(--text-soft);
  }

  .beginning {
    font-size: var(--text-s);
  }

  .day,
  .new {
    display: flex;
    margin: var(--space-4) 0 var(--space-1);
    padding-left: var(--space-3);
    font-size: var(--text-s);
    line-height: 1.4;
  }

  /* Interrupts the rail, the way a date interrupts a day. */
  .day span,
  .new span {
    padding: 2px var(--space-2) 2px 0;
    background: var(--ground);
  }

  .new {
    align-items: center;
    margin-top: var(--space-2);
    color: var(--accent-text);
    font-weight: 650;
  }

  .new::after {
    flex: 1;
    height: 1px;
    background: var(--accent);
    content: '';
  }

  .to-end {
    position: absolute;
    right: var(--space-4);
    bottom: var(--space-2);
    background: var(--raised);
    animation: enter var(--quick) var(--ease);
  }

  .typing {
    min-height: 20px;
    padding: 0 var(--space-4) 0 calc(var(--rail) + var(--space-4));
    overflow: hidden;
    color: var(--text-soft);
    font-size: var(--text-s);
    line-height: 20px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  @keyframes enter {
    from {
      opacity: 0;
      transform: translateY(4px);
    }
  }
</style>
