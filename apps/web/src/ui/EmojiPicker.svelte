<script module>
  const EMOJI = Object.entries({
    '👍': 'thumbs up yes good', '👎': 'thumbs down no bad', '❤️': 'heart love', '😂': 'laugh tears joy',
    '😀': 'grin happy smile', '😄': 'smile happy', '😅': 'sweat relief laugh', '🤣': 'rolling laugh',
    '😊': 'blush smile', '😍': 'heart eyes love', '😘': 'kiss', '😎': 'cool sunglasses',
    '🤔': 'thinking hmm', '😐': 'neutral', '🙄': 'eye roll', '😏': 'smirk',
    '😢': 'cry sad', '😭': 'sob cry', '😡': 'angry mad', '🤯': 'mind blown',
    '😱': 'scream shock', '😴': 'sleep tired', '🤒': 'sick ill', '🥳': 'party celebrate',
    '🙏': 'please thanks pray', '👏': 'clap applause', '🙌': 'hooray hands', '👋': 'wave hello bye',
    '🤝': 'handshake deal', '💪': 'strong muscle', '👀': 'eyes look', '🤷': 'shrug dunno',
    '🤦': 'facepalm', '🔥': 'fire hot', '✨': 'sparkles', '🎉': 'tada party',
    '💯': 'hundred perfect', '✅': 'check done', '❌': 'cross no', '❓': 'question',
    '❗': 'exclamation', '⏰': 'alarm clock time', '🚀': 'rocket ship', '🐛': 'bug',
    '🎮': 'game controller play', '🎲': 'dice game', '🏆': 'trophy win', '⚽': 'football soccer',
    '🎵': 'music note', '🎬': 'film movie', '🍕': 'pizza food', '🍔': 'burger food',
    '🍻': 'beer cheers', '☕': 'coffee', '🎂': 'cake birthday', '🐶': 'dog',
    '🐱': 'cat', '🌙': 'moon night', '☀️': 'sun', '🌧️': 'rain',
  });
</script>

<script>
  import Icon from './Icon.svelte';
  import Popup from './Popup.svelte';

  let { label, onpick } = $props();

  let popup;
  let query = $state('');
  let found = $derived(EMOJI.filter(([, words]) => words.includes(query.trim().toLowerCase())));

  function pick(emoji) {
    popup.close();
    onpick(emoji);
  }
</script>

<Popup
  bind:this={popup}
  {label}
  role="dialog"
  onopen={(element) => element.querySelector('input').focus()}
  onclosed={() => (query = '')}
>
  {#snippet button()}<Icon name="smile" />{/snippet}
  <div class="picker">
    <input class="input" type="search" placeholder="Find an emoji" aria-label="Find an emoji" bind:value={query} />
    {#if found.length}
      <div class="grid">
        {#each found as [emoji, words] (emoji)}
          <button type="button" aria-label={words} onclick={() => pick(emoji)}>{emoji}</button>
        {/each}
      </div>
    {:else}
      <p class="hint" role="status">No emoji found</p>
    {/if}
  </div>
</Popup>

<style>
  .picker {
    display: grid;
    gap: var(--space-2);
    width: calc(var(--control) * 6 + 18px);
    padding: var(--space-1);
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(6, 1fr);
    max-height: 240px;
    overflow-y: auto;
  }

  button {
    height: var(--control);
    padding: 0;
    border: 0;
    border-radius: var(--radius);
    background: transparent;
    font-size: 1.25rem;
    line-height: 1;
  }

  button:hover {
    background: var(--hover);
  }

  button:focus-visible {
    outline-offset: -2px;
  }

  p {
    padding: var(--space-3);
  }
</style>
