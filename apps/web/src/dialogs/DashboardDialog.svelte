<script>
  import Dialog from '../ui/Dialog.svelte';
  import Tabs from '../ui/Tabs.svelte';
  import ActivityPage from './dashboard/ActivityPage.svelte';
  import OverviewPage from './dashboard/OverviewPage.svelte';
  import PeoplePage from './dashboard/PeoplePage.svelte';

  let { onclose } = $props();

  let chosen = $state('Overview');
  /** Whose activity is shown; null for everyone's. */
  let person = $state.raw(null);

  function showActivity(someone) {
    person = someone;
    chosen = 'Activity';
  }
</script>

<Dialog title="Dashboard" size="large" {onclose}>
  <Tabs label="Dashboard" names={['Overview', 'People', 'Activity']} bind:chosen />
  {#if chosen === 'Overview'}
    <OverviewPage onpicked={showActivity} />
  {:else if chosen === 'People'}
    <PeoplePage onpicked={showActivity} />
  {:else}
    {#key person?.id}
      <ActivityPage {person} oneveryone={() => (person = null)} />
    {/key}
  {/if}
</Dialog>
