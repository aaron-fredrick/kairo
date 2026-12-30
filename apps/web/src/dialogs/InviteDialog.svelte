<script>
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';
  import Dialog from '../ui/Dialog.svelte';
  import Icon from '../ui/Icon.svelte';
  import { formatShort } from '../lib/time.js';

  let { onclose } = $props();

  let validForHours = $state(24 * 7);
  let maxUses = $state(null);
  let link = $state('');
  let invites = $state.raw(null);

  const toLink = (code) => `${window.location.origin}/#invite=${code}`;

  async function load() {
    invites = await chat.request('GET', '/api/invites');
  }
  feedback.attempt(load);

  function create(event) {
    event.preventDefault();
    feedback.attempt(async () => {
      const body = { valid_for_hours: validForHours, max_uses: maxUses };
      link = toLink((await chat.request('POST', '/api/invites', body)).code);
      await load();
    });
  }

  function copy(text) {
    feedback.attempt(async () => {
      if (!navigator.clipboard) throw new Error('Select the link and copy it by hand');
      await navigator.clipboard.writeText(text);
    }, 'Copied');
  }

  function remove(invite) {
    feedback.attempt(async () => {
      await chat.request('DELETE', `/api/invites/${invite.code}`);
      if (link === toLink(invite.code)) link = '';
      await load();
    });
  }

  function describe({ uses, max_uses: limit, expires_at: end }) {
    const used = limit ? `Used ${uses} of ${limit} times` : `Used ${uses} times`;
    return `${used}, ${end ? `ends ${formatShort(end)}` : 'never ends'}`;
  }
</script>

<Dialog title="Invite people" {onclose}>
  <div class="form">
    <form class="form" onsubmit={create}>
      <label class="field">
        <span>Valid for</span>
        <select class="input" bind:value={validForHours}>
          <option value={1}>1 hour</option>
          <option value={24}>1 day</option>
          <option value={24 * 7}>1 week</option>
          <option value={24 * 30}>30 days</option>
          <option value={null}>No limit</option>
        </select>
      </label>
      <label class="field">
        <span>Can be used</span>
        <select class="input" bind:value={maxUses}>
          <option value={null}>Any number of times</option>
          <option value={1}>Once</option>
          <option value={5}>5 times</option>
          <option value={25}>25 times</option>
        </select>
      </label>
      <div><button class="button primary">Create a link</button></div>
    </form>

    {#if link}
      <div class="link" role="status">
        <input
          class="input"
          readonly
          value={link}
          aria-label="Invite link"
          onfocus={(event) => event.currentTarget.select()}
        />
        <button type="button" class="button" onclick={() => copy(link)}>
          <Icon name="copy" size={18} />Copy
        </button>
      </div>
    {/if}

    {#if invites?.length}
      <div>
        <h3>Current links</h3>
        <ul>
          {#each invites as invite (invite.code)}
            <li>
              <span>
                {invite.code}
                <small>
                  {describe(invite)}{#if invite.created_by !== chat.me.id}, by {chat.people.get(
                      invite.created_by,
                    )?.username ?? 'someone who left'}{/if}
                </small>
              </span>
              <button
                type="button"
                class="icon-button"
                aria-label="Copy the link {invite.code}"
                onclick={() => copy(toLink(invite.code))}
              >
                <Icon name="copy" size={18} />
              </button>
              <button
                type="button"
                class="icon-button"
                aria-label="Delete the link {invite.code}"
                onclick={() => remove(invite)}
              >
                <Icon name="trash" size={18} />
              </button>
            </li>
          {/each}
        </ul>
      </div>
    {/if}
  </div>
</Dialog>

<style>
  .link {
    display: flex;
    gap: var(--space-2);
  }

  h3 {
    font-size: var(--text-m);
  }

  li {
    display: flex;
    align-items: center;
    padding: 6px 0;
  }

  li span {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  small {
    display: block;
    color: var(--text-soft);
  }
</style>
