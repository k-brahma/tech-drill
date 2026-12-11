<script lang="ts">
  import type { Snippet } from 'svelte'

  let {
    title,
    description = '',
    className = '',
    actionsClass = '',
    actions,
  }: {
    title: string
    description?: string
    className?: string
    actionsClass?: string
    actions?: Snippet
  } = $props()
</script>

<div class={`page-header ${className}`.trim()}>
  <div class="page-header-copy">
    <h1 class="page-title">{title}</h1>
    {#if description}
      <p class="page-description">{description}</p>
    {/if}
  </div>

  {#if actions}
    <div class={`page-header-actions ${actionsClass}`.trim()}>
      {@render actions()}
    </div>
  {/if}
</div>

<style>
  .page-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .page-title {
    margin: 0;
    color: #111827;
    font-size: 1.875rem;
    font-weight: 700;
  }

  .page-description {
    margin: 0.4rem 0 0;
    color: #6b7280;
    font-size: 0.875rem;
  }

  .page-header-actions {
    display: flex;
    gap: 0.5rem;
    flex-wrap: wrap;
    justify-content: flex-end;
    align-items: center;
  }

  @media (max-width: 640px) {
    .page-header {
      flex-direction: column;
      align-items: stretch;
    }

    .page-header-actions {
      justify-content: stretch;
    }

    .page-header-actions :global(.ui-btn-mobile-full) {
      width: 100%;
      justify-content: center;
      text-align: center;
    }
  }
</style>
