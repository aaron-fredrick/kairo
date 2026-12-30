<script>
  let { person, size = 32, showsPresence = false } = $props();

  let picture = $derived(person.pfp_urls?.[size > 64 ? '512' : '128']);
</script>

<span class="avatar" style:--size="{size}px" class:away={showsPresence && !person.is_online}>
  {#if picture}
    <img src={picture} alt="" width={size} height={size} loading="lazy" />
  {:else}
    <span class="initial" aria-hidden="true">{person.username[0].toUpperCase()}</span>
  {/if}
  {#if showsPresence && person.is_online}<span class="online"></span>{/if}
</span>

<style>
  .avatar {
    position: relative;
    flex: none;
    display: inline-grid;
    width: var(--size);
    height: var(--size);
  }

  img,
  .initial {
    width: 100%;
    height: 100%;
    border-radius: 28%;
    object-fit: cover;
  }

  .initial {
    display: grid;
    place-items: center;
    background: var(--hover);
    color: var(--text-soft);
    font-size: calc(var(--size) * 0.46);
    font-weight: 650;
    line-height: 1;
  }

  .away img,
  .away .initial {
    opacity: 0.55;
  }

  .online {
    position: absolute;
    right: -3px;
    bottom: -3px;
    width: 11px;
    height: 11px;
    border: 2px solid var(--panel);
    border-radius: 50%;
    background: var(--online);
  }
</style>
