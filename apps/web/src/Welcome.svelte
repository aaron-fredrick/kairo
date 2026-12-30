<script>
  import { send } from './lib/api.js';
  import { chat } from './state/chat.svelte.js';
  import Icon from './ui/Icon.svelte';

  // After the "#", so invite codes stay out of the server's logs.
  const invite = new URLSearchParams(window.location.hash.slice(1)).get('invite');

  let mode = $state(invite ? 'register' : 'join');
  let username = $state('');
  let password = $state('');
  let serverPassword = $state('');
  let problem = $state('');
  let isBusy = $state(false);

  const loadServer = () =>
    send('GET', `/api/server${invite ? `?invite=${encodeURIComponent(invite)}` : ''}`);
  let serverInfo = $state.raw(loadServer());

  const TITLES = { join: 'Join', register: 'Create an account', login: 'Sign in' };

  function isModeOpen(server, wanted) {
    if (wanted === 'login') return true;
    const isAdmitted = server.join_policy === 'open' || server.is_invite_valid;
    return isAdmitted && (wanted === 'register' || server.allow_guests);
  }

  function getMode(server) {
    return [mode, 'register', 'login'].find((wanted) => isModeOpen(server, wanted));
  }

  async function submit(event, action) {
    event.preventDefault();
    isBusy = true;
    problem = '';
    const code = invite || null;
    const details = {
      join: { password: serverPassword || null, invite: code },
      register: { username, password, server_password: serverPassword || null, invite: code },
      login: { username, password, server_password: serverPassword || null, invite: code },
    };
    try {
      await chat.signIn(action, details[action]);
      if (invite) history.replaceState(null, '', window.location.pathname);
    } catch (error) {
      problem = error.message;
    } finally {
      isBusy = false;
    }
  }

  function switchTo(next) {
    mode = next;
    problem = '';
  }
</script>

<main>
  <div class="content">
    {#await serverInfo}
      <p role="status">Looking for the server…</p>
    {:then server}
      {@const active = getMode(server)}
      {@const needsPassword =
        server.needs_password && server.join_policy === 'open' && !server.is_invite_valid}
      <h1><Icon name="bolt" size={28} />{server.name}</h1>
      {#if chat.notice}<p role="status">{chat.notice}</p>{/if}
      {#if server.is_invite_valid === false}
        <p class="problem">This invite is no longer valid. Ask for a new one.</p>
      {:else if server.join_policy === 'invite_only' && !invite}
        <p>You need an invite link to join. If you have an account, sign in.</p>
      {/if}

      <form class="form" onsubmit={(event) => submit(event, active)}>
        <h2>{TITLES[active]}</h2>
        {#if active === 'join'}
          <p class="soft">Look around as a guest. You can turn it into an account later.</p>
        {:else}
          <label class="field">
            <span>Username</span>
            <input
              class="input"
              bind:value={username}
              autocomplete="username"
              autocapitalize="none"
              spellcheck="false"
              required
              maxlength="50"
            />
            {#if active === 'register'}
              <small>2 to 32 letters, digits, dots, dashes or underscores</small>
            {/if}
          </label>
          <label class="field">
            <span>Password</span>
            <input
              class="input"
              type="password"
              bind:value={password}
              autocomplete={active === 'register' ? 'new-password' : 'current-password'}
              required
              minlength={active === 'register' ? 10 : undefined}
            />
            {#if active === 'register'}<small>At least 10 characters</small>{/if}
          </label>
        {/if}
        {#if needsPassword && active !== 'login'}
          <label class="field">
            <span>Server password</span>
            <input class="input" type="password" bind:value={serverPassword} autocomplete="off" required />
            <small>Ask the person who runs this server</small>
          </label>
        {/if}
        <p class="problem" role="alert">{problem}</p>
        <button class="button primary" disabled={isBusy}>
          {active === 'join' ? 'Join as a guest' : TITLES[active]}
        </button>
      </form>

      <div class="others">
        {#each ['join', 'register', 'login'] as other (other)}
          {#if other !== active && isModeOpen(server, other)}
            <button type="button" class="link" onclick={() => switchTo(other)}>
              {other === 'join' ? 'Join as a guest' : TITLES[other]}
            </button>
          {/if}
        {/each}
      </div>
    {:catch error}
      <p class="problem" role="alert">{error.message}.</p>
      <button class="button" onclick={() => (serverInfo = loadServer())}>Try again</button>
    {/await}
  </div>
</main>

<style>
  main {
    display: grid;
    align-items: center;
    height: 100%;
    padding: var(--space-5) var(--space-4);
    overflow-y: auto;
  }

  .content {
    display: grid;
    gap: var(--space-4);
    width: min(360px, 100%);
    margin: 0 auto;
  }

  h1 {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    font-size: var(--text-xl);
    line-height: 1.2;
    overflow-wrap: anywhere;
  }

  h1 :global(svg) {
    color: var(--accent-text);
  }

  h2 {
    font-size: var(--text-l);
  }

  .soft {
    color: var(--text-soft);
  }

  [role='alert']:empty {
    display: none;
  }

  .others {
    display: flex;
    flex-wrap: wrap;
    gap: 0 var(--space-4);
  }

  .link {
    min-height: 44px;
    padding: 0;
    border: 0;
    background: none;
    color: var(--accent-text);
    text-decoration: underline;
    text-underline-offset: 3px;
  }
</style>
