<script>
  import { tick } from 'svelte';

  /**
   * A button that opens a surface next to it, inside the window. The browser's popover closes
   * it on Escape or a click elsewhere, and returns focus to the button.
   */
  let {
    label,
    role,
    buttonClass = 'icon-button',
    button,
    onopen = () => {},
    onclosed = () => {},
    children,
  } = $props();

  const EDGE = 8;
  const GAP = 4;
  const id = $props.id();
  let trigger;
  let popup;
  let isOpen = $state(false);

  export function close() {
    popup.hidePopover();
  }

  function place() {
    const anchor = trigger.getBoundingClientRect();
    const spaceBelow = window.innerHeight - anchor.bottom - GAP - EDGE;
    const spaceAbove = anchor.top - GAP - EDGE;
    popup.style.maxHeight = '';
    const goesUp = popup.offsetHeight > spaceBelow && spaceAbove > spaceBelow;
    popup.style.maxHeight = `${goesUp ? spaceAbove : spaceBelow}px`;
    const { offsetHeight: height, offsetWidth: width } = popup;
    const left = Math.min(anchor.left, window.innerWidth - width - EDGE);
    popup.style.left = `${Math.max(left, EDGE)}px`;
    popup.style.top = `${goesUp ? anchor.top - GAP - height : anchor.bottom + GAP}px`;
    popup.style.transformOrigin = goesUp ? 'bottom left' : 'top left';
  }

  async function handleToggle({ newState }) {
    isOpen = newState === 'open';
    // Its size is known only once the content is there.
    await tick();
    if (!popup) return; // what was chosen removed the button, and this with it
    if (!isOpen) {
      popup.style.visibility = '';
      onclosed();
      return;
    }
    place();
    popup.style.visibility = 'visible';
    onopen(popup);
  }
</script>

<svelte:window
  onresize={() => isOpen && close()}
  onscrollcapture={(event) => isOpen && !popup.contains(event.target) && close()}
/>

<button
  bind:this={trigger}
  type="button"
  class={buttonClass}
  aria-label={label}
  title={label}
  aria-haspopup={role}
  aria-expanded={isOpen}
  aria-controls={id}
  popovertarget={id}
>
  {@render button()}
</button>
<div bind:this={popup} {id} {role} aria-label={label} popover="auto" ontoggle={handleToggle}>
  {#if isOpen}{@render children()}{/if}
</div>

<style>
  [popover] {
    position: fixed;
    visibility: hidden; /* until it is placed */
    inset: auto;
    margin: 0;
    padding: var(--space-1);
    border: 1px solid var(--line);
    border-radius: 8px;
    background: var(--raised);
    color: var(--text);
    overflow-y: auto;
    overscroll-behavior: contain;
    box-shadow: 0 6px 20px rgb(12 10 7 / 0.28);
  }

  [popover]:popover-open {
    animation: enter var(--quick) var(--ease);
  }

  @keyframes enter {
    from {
      opacity: 0;
      transform: scale(0.97);
    }
  }
</style>
