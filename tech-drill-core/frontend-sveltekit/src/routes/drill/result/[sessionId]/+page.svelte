<script>
  import { page } from '$app/state'
  import { onMount } from 'svelte'
  import ErrorMessage from '$lib/components/common/ErrorMessage.svelte'
  import { drillService } from '$lib/services/drillService.js'
  import { t, uiLocale } from '$lib/i18n.js'

  /** @typedef {{ id: string, answered: number, correct: number, partial: number, wrong: number }} DrillSession */
  let session = $state(/** @type {DrillSession | null} */ (null))
  let loading = $state(true)
  let errorMessage = $state('')

  onMount(async () => {
    try {
      session = await drillService.getSession(page.params.sessionId)
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'drill.loadResultFailed')
    } finally {
      loading = false
    }
  })
</script>

<svelte:head><title>{t($uiLocale, 'drill.completedHeading')} | TechDrill</title></svelte:head>

<main class="result-page">
  {#if loading}
    <p>{t($uiLocale, 'common.loading')}</p>
  {:else if errorMessage}
    <ErrorMessage error={errorMessage} />
  {:else if session}
    <section class="result-card">
      <h1>{t($uiLocale, 'drill.completedHeading')}</h1>
      {#if page.url.searchParams.get('message')}
        <p class="result-message">{page.url.searchParams.get('message')}</p>
      {/if}
      <div class="result-grid">
        <div class="result-item">
          <strong>{session.answered}</strong><span>{t($uiLocale, 'drill.answerCount')}</span>
        </div>
        <div class="result-item correct"><strong>{session.correct}</strong><span>○</span></div>
        <div class="result-item partial"><strong>{session.partial}</strong><span>△</span></div>
        <div class="result-item wrong"><strong>{session.wrong}</strong><span>×</span></div>
      </div>
      <div class="actions">
        <a class="ui-btn ui-btn-primary" href="/drill">{t($uiLocale, 'drill.retry')}</a>
        <a class="ui-btn ui-btn-secondary" href="/history">{t($uiLocale, 'drill.viewHistory')}</a>
      </div>
    </section>
  {/if}
</main>

<style>
  .result-page {
    max-width: 760px;
    margin: 0 auto;
    padding: 1.5rem 1rem 4rem;
  }
  .result-card {
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 0.75rem;
    padding: 1.5rem;
    box-shadow: 0 1px 3px rgb(0 0 0 / 6%);
  }
  h1 {
    font-size: 1.375rem;
    margin: 0 0 1.25rem;
    color: #111827;
  }
  .result-message {
    color: #6b7280;
  }
  .result-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 0.75rem;
    margin-bottom: 1.25rem;
  }
  .result-item {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    text-align: center;
    background: #f9fafb;
    border-radius: 0.5rem;
    padding: 0.875rem 0.5rem;
    color: #6b7280;
  }
  .result-item strong {
    color: #111827;
    font-size: 1.5rem;
  }
  .result-item.correct strong {
    color: #059669;
  }
  .result-item.partial strong {
    color: #d97706;
  }
  .result-item.wrong strong {
    color: #dc2626;
  }
  .actions {
    display: flex;
    gap: 0.75rem;
  }
</style>
