<script>
  import { onMount } from 'svelte'
  import { formatCredits } from '$lib/billing/format.js'
  import { t, uiLocale } from '$lib/i18n.js'
  import { billingService } from '$lib/services/billingService.js'

  let status = $state(/** @type {any} */ (null))
  let loading = $state(false)
  let errorMessage = $state('')

  onMount(() => {
    void refresh()
  })

  // webhook の反映は Stripe からの戻りより遅れることがあるため、手動で読み直せるようにする
  async function refresh() {
    loading = true
    errorMessage = ''
    try {
      status = await billingService.getStatus()
    } catch {
      errorMessage = t($uiLocale, 'billing.loadFailed')
    } finally {
      loading = false
    }
  }
</script>

<svelte:head><title>{t($uiLocale, 'billing.successTitle')} | TechDrill</title></svelte:head>

<main class="result-page">
  <h1>{t($uiLocale, 'billing.successTitle')}</h1>
  <p>{t($uiLocale, 'billing.successMessage')}</p>

  {#if errorMessage}<p class="error" role="alert">{errorMessage}</p>{/if}

  {#if status}
    <dl class="summary">
      <div>
        <dt>{t($uiLocale, 'billing.planTitle')}</dt>
        <dd data-testid="success-plan-status">
          {status.subscription
            ? `${status.subscription.plan_name}（${t($uiLocale, `billing.statusLabels.${status.subscription.status}`)}）`
            : t($uiLocale, 'billing.noPlan')}
        </dd>
      </div>
      <div>
        <dt>{t($uiLocale, 'billing.spendable')}</dt>
        <dd data-testid="success-balance">{formatCredits(status.balance.spendable, $uiLocale)}</dd>
      </div>
    </dl>
  {/if}

  <div class="actions">
    <button type="button" class="ui-btn ui-btn-secondary" onclick={refresh} disabled={loading}>
      {loading ? t($uiLocale, 'billing.refreshing') : t($uiLocale, 'billing.refresh')}
    </button>
    <a class="ui-btn ui-btn-primary" href="/billing">{t($uiLocale, 'billing.backToBilling')}</a>
  </div>
</main>

<style>
  .result-page {
    max-width: 560px;
    margin: 3rem auto;
    padding: 2rem 1rem;
    text-align: center;
  }
  h1 {
    font-size: 1.375rem;
    color: #111827;
    margin: 0 0 0.75rem;
  }
  p {
    color: #4b5563;
    line-height: 1.6;
  }
  .summary {
    display: grid;
    gap: 0.5rem;
    margin: 1.5rem 0;
    padding: 1rem;
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    text-align: left;
  }
  .summary div {
    display: flex;
    justify-content: space-between;
    gap: 1rem;
  }
  dt {
    color: #6b7280;
  }
  dd {
    margin: 0;
    color: #111827;
    font-weight: 600;
  }
  .actions {
    display: flex;
    justify-content: center;
    gap: 0.75rem;
    flex-wrap: wrap;
    margin-top: 1rem;
  }
  .error {
    color: #b91c1c;
  }
</style>
