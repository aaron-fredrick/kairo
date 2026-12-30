<script>
  import { untrack } from 'svelte';
  import { chat } from '../state/chat.svelte.js';
  import { feedback } from '../state/feedback.svelte.js';

  let settings = $state(untrack(() => ({ ...chat.settings })));

  function save(event) {
    event.preventDefault();
    feedback.attempt(() => chat.request('PUT', '/api/settings', settings), 'Settings saved');
  }
</script>

<form class="form" onsubmit={save}>
  <label class="field">
    <span>Server name</span>
    <input class="input" bind:value={settings.name} required maxlength="50" />
  </label>
  <fieldset>
    <legend>Who can join</legend>
    <label class="check">
      <input type="radio" value="open" bind:group={settings.join_policy} />
      <span>Everyone who can reach this server</span>
    </label>
    <label class="check">
      <input type="radio" value="invite_only" bind:group={settings.join_policy} />
      <span>
        Only people with an invite
        <small>People who already have an account can still sign in</small>
      </span>
    </label>
  </fieldset>
  <label class="check">
    <input type="checkbox" bind:checked={settings.allow_guests} />
    <span>
      Allow guests
      <small>Guests join without an account and cannot have roles</small>
    </span>
  </label>
  <div><button class="button primary">Save</button></div>
</form>

<style>
  .form {
    max-width: 480px;
  }

  fieldset {
    margin: 0;
    padding: 0;
    border: 0;
  }

  legend {
    padding: 0;
    font-weight: 600;
  }
</style>
