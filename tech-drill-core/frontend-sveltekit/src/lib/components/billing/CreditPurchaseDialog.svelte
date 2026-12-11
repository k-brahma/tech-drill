<script>
  import DialogShell from '$lib/components/common/DialogShell.svelte'
  import { billingErrorKey } from '$lib/billing/errors.js'
  import { formatCredits, formatMoney } from '$lib/billing/format.js'
  import { t, uiLocale } from '$lib/i18n.js'
  import { billingService, redirectToStripe } from '$lib/services/billingService.js'
  import {
    closeCreditPurchaseDialog,
    creditPurchaseDialog,
  } from '$lib/stores/creditPurchaseDialog.js'

  let status = $state(/** @type {any} */ (null))
  let loading = $state(false)
  let pendingCode = $state('')
  let errorMessage = $state('')

  const balance = $derived(status?.balance?.spendable ?? $creditPurchaseDialog.balance ?? 0)
  const subscribed = $derived(
    Boolean(status?.subscription?.is_active ?? $creditPurchaseDialog.hasSubscription)
  )
  const plan = $derived(subscribed ? null : (status?.plans?.[0] ?? null))

  $effect(() => {
    if (!$creditPurchaseDialog.open) return
    void loadStatus()
  })

  async function loadStatus() {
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

  /** @param {string} code @param {() => Promise<string>} createCheckout */
  async function startCheckout(code, createCheckout) {
    if (pendingCode) return
    pendingCode = code
    errorMessage = ''
    try {
      redirectToStripe(await createCheckout())
    } catch (error) {
      errorMessage = t($uiLocale, billingErrorKey(error, 'billing.checkoutStartFailed'))
      pendingCode = ''
    }
  }
</script>

<DialogShell
  open={$creditPurchaseDialog.open}
  onClose={closeCreditPurchaseDialog}
  labelledBy="credit-purchase-dialog-title"
  surfaceClass="credit-purchase-dialog"
  mobileFullscreen={true}
>
  <div class="dialog-header">
    <h2 id="credit-purchase-dialog-title">{t($uiLocale, 'billing.dialogTitle')}</h2>
    <button
      type="button"
      class="close-button"
      onclick={closeCreditPurchaseDialog}
      aria-label={t($uiLocale, 'billing.close')}
    >
      ×
    </button>
  </div>

  <div class="dialog-body">
    <p class="lead">{t($uiLocale, 'billing.dialogBody')}</p>
    <div class="balance-box">
      <span>{t($uiLocale, 'billing.dialogBalance')}</span>
      <strong data-testid="dialog-balance">{formatCredits(balance, $uiLocale)}</strong>
    </div>

    {#if errorMessage}
      <p class="error-box" role="alert">{errorMessage}</p>
    {/if}

    {#if loading && !status}
      <p class="muted">{t($uiLocale, 'common.loading')}</p>
    {:else if status && !status.stripe_enabled}
      <p class="muted">{t($uiLocale, 'billing.stripeDisabled')}</p>
    {:else if status}
      {#if plan}
        <section class="offer plan-offer" aria-labelledby="dialog-plan-heading">
          <div>
            <h3 id="dialog-plan-heading">{t($uiLocale, 'billing.planOfferTitle')}: {plan.name}</h3>
            <p>
              {t($uiLocale, 'billing.planPrice', {
                price: formatMoney(plan.amount_minor, plan.currency, $uiLocale),
              })}
              ・{t($uiLocale, 'billing.planCredits', {
                credits: formatCredits(plan.monthly_credits, $uiLocale),
              })}
            </p>
          </div>
          <button
            type="button"
            class="ui-btn ui-btn-primary"
            disabled={Boolean(pendingCode)}
            onclick={() =>
              startCheckout(`plan:${plan.code}`, () =>
                billingService.createSubscriptionCheckout(plan.code)
              )}
          >
            {pendingCode === `plan:${plan.code}`
              ? t($uiLocale, 'billing.redirecting')
              : t($uiLocale, 'billing.subscribeButton')}
          </button>
        </section>
      {/if}

      <section aria-labelledby="dialog-packs-heading">
        <h3 id="dialog-packs-heading" class="section-title">
          {t($uiLocale, 'billing.packsTitle')}
        </h3>
        <div class="pack-list">
          {#each status.credit_packs as pack (pack.code)}
            <div class="offer">
              <div>
                <h4>{pack.name}</h4>
                <p>
                  {t($uiLocale, 'billing.packCredits', {
                    credits: formatCredits(pack.credits, $uiLocale),
                  })}・{formatMoney(pack.amount_minor, pack.currency, $uiLocale)}
                </p>
              </div>
              <button
                type="button"
                class="ui-btn ui-btn-secondary"
                aria-label={`${t($uiLocale, 'billing.purchaseButton')}: ${pack.name}`}
                disabled={Boolean(pendingCode)}
                onclick={() =>
                  startCheckout(`pack:${pack.code}`, () =>
                    billingService.createPackCheckout(pack.code)
                  )}
              >
                {pendingCode === `pack:${pack.code}`
                  ? t($uiLocale, 'billing.redirecting')
                  : t($uiLocale, 'billing.purchaseButton')}
              </button>
            </div>
          {:else}
            <p class="muted">{t($uiLocale, 'billing.emptyPacks')}</p>
          {/each}
        </div>
      </section>
    {/if}
  </div>

  <div class="dialog-footer">
    <a href="/billing" onclick={closeCreditPurchaseDialog}>{t($uiLocale, 'billing.openBilling')}</a>
    <button type="button" class="ui-btn ui-btn-secondary" onclick={closeCreditPurchaseDialog}>
      {t($uiLocale, 'billing.close')}
    </button>
  </div>
</DialogShell>

<style>
  :global(.credit-purchase-dialog) {
    max-width: 540px;
  }

  .dialog-header,
  .dialog-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 1rem 1.25rem;
    border-bottom: 1px solid #e5e7eb;
  }

  .dialog-footer {
    border-top: 1px solid #e5e7eb;
    border-bottom: 0;
  }

  .dialog-footer a {
    color: #4f46e5;
    font-weight: 600;
    font-size: 0.875rem;
    text-decoration: none;
  }

  h2 {
    margin: 0;
    font-size: 1.125rem;
    color: #111827;
  }

  h3,
  h4 {
    margin: 0 0 0.25rem;
    font-size: 0.9375rem;
    color: #111827;
  }

  p {
    margin: 0;
  }

  .close-button {
    width: 2rem;
    height: 2rem;
    border: 1px solid #e5e7eb;
    border-radius: 0.375rem;
    background: white;
    color: #4b5563;
    font-size: 1.25rem;
    line-height: 1;
    cursor: pointer;
  }

  .dialog-body {
    display: grid;
    gap: 1rem;
    padding: 1.25rem;
    overflow-y: auto;
  }

  .lead {
    color: #374151;
    font-size: 0.9375rem;
    line-height: 1.6;
  }

  .balance-box {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    padding: 0.75rem 1rem;
    border-radius: 0.5rem;
    background: #eef2ff;
    color: #4338ca;
    font-size: 0.875rem;
  }

  .balance-box strong {
    font-size: 1.25rem;
  }

  .section-title {
    margin-bottom: 0.5rem;
  }

  .pack-list {
    display: grid;
    gap: 0.5rem;
  }

  .offer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 0.75rem 1rem;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    background: white;
  }

  .offer p {
    color: #6b7280;
    font-size: 0.8125rem;
  }

  .plan-offer {
    border-color: #c7d2fe;
    background: #f5f7ff;
  }

  .offer button {
    flex-shrink: 0;
  }

  .error-box {
    padding: 0.75rem 1rem;
    border-radius: 0.5rem;
    background: #fef2f2;
    color: #991b1b;
    font-size: 0.875rem;
  }

  .muted {
    color: #6b7280;
    font-size: 0.875rem;
  }

  @media (max-width: 640px) {
    .offer,
    .dialog-footer {
      flex-direction: column;
      align-items: stretch;
    }
  }
</style>
