<script>
  import { onMount } from 'svelte'
  import ErrorMessage from '$lib/components/common/ErrorMessage.svelte'
  import LegalLinks from '$lib/components/billing/LegalLinks.svelte'
  import { billingErrorKey } from '$lib/billing/errors.js'
  import { formatCredits, formatDate, formatDateTime, formatMoney } from '$lib/billing/format.js'
  import { t, uiLocale } from '$lib/i18n.js'
  import { billingService, redirectToStripe } from '$lib/services/billingService.js'

  let status = $state(/** @type {any} */ (null))
  let loading = $state(true)
  let errorMessage = $state('')
  let actionError = $state('')
  let pendingAction = $state('')

  const subscription = $derived(status?.subscription ?? null)
  const plan = $derived(status?.plans?.[0] ?? null)
  const canSubscribe = $derived(Boolean(plan) && !subscription?.is_active)
  const locale = $derived($uiLocale)

  onMount(() => {
    void load()
  })

  async function load() {
    loading = true
    errorMessage = ''
    try {
      status = await billingService.getStatus()
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'billing.loadFailed')
    } finally {
      loading = false
    }
  }

  /**
   * @param {string} key
   * @param {() => Promise<string>} createUrl
   * @param {string} fallbackKey
   */
  async function goToStripe(key, createUrl, fallbackKey) {
    if (pendingAction) return
    pendingAction = key
    actionError = ''
    try {
      redirectToStripe(await createUrl())
    } catch (error) {
      actionError = t($uiLocale, billingErrorKey(error, fallbackKey))
      pendingAction = ''
    }
  }

  /** @param {string} key @param {string} label */
  function buttonLabel(key, label) {
    return pendingAction === key ? t($uiLocale, 'billing.redirecting') : label
  }
</script>

<svelte:head><title>{t($uiLocale, 'billing.pageTitle')} | TechDrill</title></svelte:head>

<main class="billing-page">
  <div class="page-head">
    <h1 class="page-title">{t($uiLocale, 'billing.pageTitle')}</h1>
    <button type="button" class="ui-btn ui-btn-secondary" onclick={load} disabled={loading}>
      {loading ? t($uiLocale, 'billing.refreshing') : t($uiLocale, 'billing.refresh')}
    </button>
  </div>

  {#if errorMessage}<ErrorMessage error={errorMessage} />{/if}
  {#if actionError}<p class="error-box" role="alert">{actionError}</p>{/if}

  {#if loading && !status}
    <p class="muted">{t($uiLocale, 'common.loading')}</p>
  {:else if status}
    <section class="card" aria-labelledby="plan-heading">
      <h2 id="plan-heading">{t($uiLocale, 'billing.planTitle')}</h2>
      {#if subscription}
        <div class="plan-row">
          <strong class="plan-name">{subscription.plan_name}</strong>
          <span class="status-badge status-{subscription.status}" data-testid="subscription-status">
            {t($uiLocale, `billing.statusLabels.${subscription.status}`)}
          </span>
        </div>
        {#if subscription.status === 'past_due' && subscription.grace_until}
          <p class="warning">
            {t($uiLocale, 'billing.pastDueNotice', {
              date: formatDate(subscription.grace_until, locale),
            })}
          </p>
        {:else if subscription.current_period_end && subscription.is_active}
          <p class="muted">
            {subscription.cancel_at_period_end
              ? t($uiLocale, 'billing.endsOn', {
                  date: formatDate(subscription.current_period_end, locale),
                })
              : t($uiLocale, 'billing.renewsOn', {
                  date: formatDate(subscription.current_period_end, locale),
                })}
          </p>
        {/if}
      {:else}
        <p class="muted">{t($uiLocale, 'billing.noPlan')}</p>
      {/if}

      {#if !status.stripe_enabled}
        <p class="muted">{t($uiLocale, 'billing.stripeDisabled')}</p>
      {:else}
        {#if canSubscribe && plan}
          <div class="offer plan-offer">
            <div>
              <h3>{t($uiLocale, 'billing.planOfferTitle')}: {plan.name}</h3>
              <p>
                {t($uiLocale, 'billing.planPrice', {
                  price: formatMoney(plan.amount_minor, plan.currency, locale),
                })}・{t($uiLocale, 'billing.planCredits', {
                  credits: formatCredits(plan.monthly_credits, locale),
                })}
              </p>
            </div>
            <button
              type="button"
              class="ui-btn ui-btn-primary"
              disabled={Boolean(pendingAction)}
              onclick={() =>
                goToStripe(
                  'subscribe',
                  () => billingService.createSubscriptionCheckout(plan.code),
                  'billing.checkoutStartFailed'
                )}
            >
              {buttonLabel('subscribe', t($uiLocale, 'billing.subscribeButton'))}
            </button>
          </div>
        {/if}
        {#if status.has_billing_account && subscription}
          <div class="manage-row">
            <button
              type="button"
              class="ui-btn ui-btn-secondary"
              disabled={Boolean(pendingAction)}
              onclick={() =>
                goToStripe(
                  'portal',
                  () => billingService.createPortalSession(),
                  'billing.portalFailed'
                )}
            >
              {buttonLabel('portal', t($uiLocale, 'billing.manageSubscription'))}
            </button>
            <p class="muted small">{t($uiLocale, 'billing.manageHint')}</p>
          </div>
        {/if}
      {/if}
    </section>

    <section class="card" aria-labelledby="balance-heading">
      <h2 id="balance-heading">{t($uiLocale, 'billing.balanceTitle')}</h2>
      <div class="balance-grid">
        <div class="balance-cell primary">
          <span>{t($uiLocale, 'billing.spendable')}</span>
          <strong data-testid="balance-spendable"
            >{formatCredits(status.balance.spendable, locale)}</strong
          >
        </div>
        <div class="balance-cell">
          <span>{t($uiLocale, 'billing.monthlyBucket')}</span>
          <strong data-testid="balance-monthly"
            >{formatCredits(status.balance.monthly, locale)}</strong
          >
          <small>
            {#if !status.balance.monthly_active}
              {#if subscription}{t($uiLocale, 'billing.monthlyInactive')}{/if}
            {:else if status.policy.monthly_rollover}
              {t($uiLocale, 'billing.monthlyRollsOver')}
            {:else if status.balance.monthly_period_end}
              {t($uiLocale, 'billing.monthlyResetsOn', {
                date: formatDate(status.balance.monthly_period_end, locale),
              })}
            {/if}
          </small>
        </div>
        <div class="balance-cell">
          <span>{t($uiLocale, 'billing.purchasedBucket')}</span>
          <strong data-testid="balance-purchased"
            >{formatCredits(status.balance.purchased, locale)}</strong
          >
          <small>{t($uiLocale, 'billing.purchasedNeverExpire')}</small>
        </div>
      </div>
      <p class="muted small">
        {t($uiLocale, 'billing.rateNote', {
          input: status.policy.input_credits_per_1k,
          output: status.policy.output_credits_per_1k,
        })}
      </p>
    </section>

    {#if status.stripe_enabled}
      <section class="card" aria-labelledby="packs-heading">
        <h2 id="packs-heading">{t($uiLocale, 'billing.packsTitle')}</h2>
        <p class="muted small">{t($uiLocale, 'billing.packsHint')}</p>
        <div class="pack-list">
          {#each status.credit_packs as pack (pack.code)}
            <div class="offer">
              <div>
                <h3>{pack.name}</h3>
                <p>
                  {t($uiLocale, 'billing.packCredits', {
                    credits: formatCredits(pack.credits, locale),
                  })}・{formatMoney(pack.amount_minor, pack.currency, locale)}
                </p>
              </div>
              <button
                type="button"
                class="ui-btn ui-btn-secondary"
                aria-label={`${t($uiLocale, 'billing.purchaseButton')}: ${pack.name}`}
                disabled={Boolean(pendingAction)}
                onclick={() =>
                  goToStripe(
                    `pack:${pack.code}`,
                    () => billingService.createPackCheckout(pack.code),
                    'billing.checkoutStartFailed'
                  )}
              >
                {buttonLabel(`pack:${pack.code}`, t($uiLocale, 'billing.purchaseButton'))}
              </button>
            </div>
          {:else}
            <p class="muted">{t($uiLocale, 'billing.emptyPacks')}</p>
          {/each}
        </div>
      </section>
    {/if}

    <section class="card" aria-labelledby="usage-heading">
      <h2 id="usage-heading">
        {t($uiLocale, 'billing.usageTitle', { days: status.usage_summary.days })}
      </h2>
      {#if status.usage_summary.total_calls === 0}
        <p class="muted">{t($uiLocale, 'billing.usageEmpty')}</p>
      {:else}
        <p class="usage-total">
          {t($uiLocale, 'billing.usageTotal', {
            credits: formatCredits(status.usage_summary.total_credits, locale),
            calls: status.usage_summary.total_calls,
          })}
        </p>
        <ul class="feature-list">
          {#each status.usage_summary.by_feature as row (row.key)}
            <li>
              <span>{t($uiLocale, `billing.featureLabels.${row.key}`)}</span>
              <span>
                {t($uiLocale, 'billing.usageTotal', {
                  credits: formatCredits(row.credits, locale),
                  calls: row.calls,
                })}
              </span>
            </li>
          {/each}
        </ul>
      {/if}
    </section>

    <section class="card" aria-labelledby="ledger-heading">
      <h2 id="ledger-heading">{t($uiLocale, 'billing.ledgerTitle')}</h2>
      {#if status.ledger_entries.length === 0}
        <p class="muted">{t($uiLocale, 'billing.emptyLedger')}</p>
      {:else}
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t($uiLocale, 'billing.dateColumn')}</th>
                <th>{t($uiLocale, 'billing.kindColumn')}</th>
                <th class="num">{t($uiLocale, 'billing.amountColumn')}</th>
                <th class="num">{t($uiLocale, 'billing.balanceColumn')}</th>
              </tr>
            </thead>
            <tbody>
              {#each status.ledger_entries as entry (entry.id)}
                <tr>
                  <td>{formatDateTime(entry.created_at, locale)}</td>
                  <td>
                    {t($uiLocale, `billing.kindLabels.${entry.kind}`)}
                    {#if entry.feature}
                      <span class="muted small">
                        （{t($uiLocale, `billing.featureLabels.${entry.feature}`)}）
                      </span>
                    {/if}
                  </td>
                  <td class="num" class:negative={entry.amount < 0}>
                    {entry.amount > 0 ? '+' : ''}{formatCredits(entry.amount, locale)}
                  </td>
                  <td class="num">{formatCredits(entry.balance_after, locale)}</td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      {/if}
    </section>

    <section class="card" aria-labelledby="purchases-heading">
      <h2 id="purchases-heading">{t($uiLocale, 'billing.purchaseHistoryTitle')}</h2>
      {#if status.purchase_history.length === 0}
        <p class="muted">{t($uiLocale, 'billing.emptyPurchases')}</p>
      {:else}
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t($uiLocale, 'billing.dateColumn')}</th>
                <th>{t($uiLocale, 'billing.typeColumn')}</th>
                <th class="num">{t($uiLocale, 'billing.priceColumn')}</th>
              </tr>
            </thead>
            <tbody>
              {#each status.purchase_history as item (item.provider_transaction_id)}
                <tr>
                  <td>{formatDateTime(item.purchased_at, locale)}</td>
                  <td>{t($uiLocale, `billing.typeLabels.${item.transaction_type}`)}</td>
                  <td class="num">{formatMoney(item.amount_minor, item.currency, locale)}</td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      {/if}
    </section>

    <LegalLinks />
  {/if}
</main>

<style>
  .billing-page {
    max-width: 800px;
    margin: 0 auto;
    padding: 1.5rem 1rem 4rem;
  }
  .page-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1.25rem;
  }
  .page-title {
    font-size: 1.375rem;
    color: #111827;
    margin: 0;
  }
  .card {
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    padding: 1.25rem;
    margin-bottom: 1rem;
  }
  .card h2 {
    font-size: 1rem;
    color: #111827;
    margin: 0 0 0.75rem;
  }
  h3 {
    font-size: 0.9375rem;
    color: #111827;
    margin: 0 0 0.25rem;
  }
  p {
    margin: 0;
  }
  .plan-row {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    margin-bottom: 0.5rem;
  }
  .plan-name {
    font-size: 1.125rem;
    color: #111827;
  }
  .status-badge {
    font-size: 0.75rem;
    padding: 0.125rem 0.6rem;
    border-radius: 9999px;
    background: #f3f4f6;
    color: #374151;
  }
  .status-active,
  .status-trialing {
    background: #dcfce7;
    color: #166534;
  }
  .status-past_due,
  .status-unpaid {
    background: #fef3c7;
    color: #92400e;
  }
  .warning {
    color: #92400e;
    font-size: 0.875rem;
  }
  .offer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 0.75rem 1rem;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    margin-top: 0.75rem;
  }
  .offer p {
    color: #6b7280;
    font-size: 0.8125rem;
  }
  .offer button {
    flex-shrink: 0;
  }
  .plan-offer {
    border-color: #c7d2fe;
    background: #f5f7ff;
  }
  .manage-row {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    flex-wrap: wrap;
    margin-top: 0.75rem;
  }
  .balance-grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 0.75rem;
    margin-bottom: 0.75rem;
  }
  .balance-cell {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding: 0.75rem;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    color: #6b7280;
    font-size: 0.75rem;
  }
  .balance-cell strong {
    color: #111827;
    font-size: 1.375rem;
  }
  .balance-cell.primary {
    background: #eef2ff;
    border-color: #c7d2fe;
  }
  .balance-cell.primary strong {
    color: #4338ca;
  }
  .pack-list {
    display: grid;
    gap: 0.25rem;
  }
  .usage-total {
    color: #111827;
    font-weight: 600;
    margin-bottom: 0.5rem;
  }
  .feature-list {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .feature-list li {
    display: flex;
    justify-content: space-between;
    padding: 0.5rem 0;
    border-bottom: 1px solid #f3f4f6;
    font-size: 0.875rem;
    color: #374151;
  }
  .table-wrap {
    overflow-x: auto;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.8125rem;
  }
  th,
  td {
    text-align: left;
    padding: 0.5rem;
    border-bottom: 1px solid #f3f4f6;
    white-space: nowrap;
  }
  th {
    color: #6b7280;
    font-weight: 500;
  }
  .num {
    text-align: right;
  }
  .negative {
    color: #b91c1c;
  }
  .muted {
    color: #6b7280;
    font-size: 0.875rem;
  }
  .small {
    font-size: 0.75rem;
  }
  .error-box {
    padding: 0.75rem 1rem;
    border-radius: 0.5rem;
    background: #fef2f2;
    color: #991b1b;
    font-size: 0.875rem;
    margin-bottom: 1rem;
  }
  @media (max-width: 640px) {
    .balance-grid {
      grid-template-columns: 1fr;
    }
    .offer {
      flex-direction: column;
      align-items: stretch;
    }
  }
</style>
