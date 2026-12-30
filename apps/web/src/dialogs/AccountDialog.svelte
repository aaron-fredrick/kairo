<script>
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';
  import Avatar from '../ui/Avatar.svelte';
  import Dialog from '../ui/Dialog.svelte';
  import Icon from '../ui/Icon.svelte';

  let { onclose } = $props();

  let picker;
  let isUploading = $state(false);
  let username = $state('');
  let password = $state('');
  let currentPassword = $state('');
  let problem = $state('');

  async function changePicture() {
    const [file] = picker.files;
    picker.value = '';
    if (!file) return;
    isUploading = true;
    await feedback.attempt(async () => {
      const form = new FormData();
      form.append('file', file);
      const { pfp_upload_id } = await chat.request('POST', '/api/data/upload/pfp', form);
      await chat.request('POST', '/api/users/me/pfp', { pfp_upload_id });
    }, 'Your picture was changed');
    isUploading = false;
  }

  async function submit(event, task, success) {
    event.preventDefault();
    problem = '';
    try {
      await task();
    } catch (error) {
      problem = error.message;
      return;
    }
    feedback.show(success);
    onclose();
  }

  const claim = () =>
    chat.request('POST', '/api/users/me/claim', { username, password }).then(() => chat.refresh());
  const changePassword = () =>
    chat.request('POST', '/api/users/me/password', {
      current_password: currentPassword,
      new_password: password,
    });

  async function signOut() {
    if (chat.me.is_guest) {
      const isSure = await feedback.confirm({
        title: 'Leave as a guest?',
        text: 'Guests cannot sign in again. Create an account first to keep your name and messages.',
        action: 'Leave',
      });
      if (!isSure) return;
    }
    onclose();
    await chat.signOut();
  }
</script>

<Dialog title={chat.me.username} {onclose}>
  <div class="sections">
    <div class="picture">
      <Avatar person={chat.me} size={72} />
      <button type="button" class="button" disabled={isUploading} onclick={() => picker.click()}>
        {isUploading ? 'Uploading…' : 'Change picture'}
      </button>
      <input
        bind:this={picker}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/gif"
        hidden
        onchange={changePicture}
      />
    </div>

    {#if chat.me.is_guest}
      <form class="form" onsubmit={(event) => submit(event, claim, 'Your account is ready')}>
        <h3>Create an account</h3>
        <p class="hint">You keep your messages, and can sign in on other devices.</p>
        <label class="field">
          <span>Username</span>
          <input
            class="input"
            bind:value={username}
            autocomplete="username"
            autocapitalize="none"
            spellcheck="false"
            required
            minlength="2"
            maxlength="32"
          />
          <small>Letters, digits, dots, dashes or underscores</small>
        </label>
        <label class="field">
          <span>Password</span>
          <input
            class="input"
            type="password"
            bind:value={password}
            autocomplete="new-password"
            required
            minlength="10"
          />
          <small>At least 10 characters</small>
        </label>
        {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
        <div><button class="button primary">Create account</button></div>
      </form>
    {:else}
      <details>
        <summary>Change password</summary>
        <form
          class="form"
          onsubmit={(event) => submit(event, changePassword, 'Your password was changed')}
        >
          <!-- Tells password managers whose password this is. -->
          <input type="text" autocomplete="username" value={chat.me.username} hidden readonly />
          <label class="field">
            <span>Current password</span>
            <input
              class="input"
              type="password"
              bind:value={currentPassword}
              autocomplete="current-password"
              required
            />
          </label>
          <label class="field">
            <span>New password</span>
            <input
              class="input"
              type="password"
              bind:value={password}
              autocomplete="new-password"
              required
              minlength="10"
            />
            <small>At least 10 characters. Your other devices are signed out.</small>
          </label>
          {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
          <div><button class="button primary">Change password</button></div>
        </form>
      </details>
    {/if}

    <div>
      <button type="button" class="button" onclick={signOut}>
        <Icon name="leave" size={18} />{chat.me.is_guest ? 'Leave' : 'Sign out'}
      </button>
    </div>
  </div>
</Dialog>

<style>
  .sections {
    display: grid;
    gap: var(--space-5);
  }

  .picture {
    display: flex;
    align-items: center;
    gap: var(--space-4);
  }

  h3 {
    font-size: 1rem;
  }

  summary {
    min-height: 44px;
    font-weight: 600;
    line-height: 44px;
    cursor: pointer;
  }
</style>
