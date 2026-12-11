import { writable } from 'svelte/store'

const initialState = {
  open: false,
  balance: 0,
  reason: '',
  hasSubscription: false,
}

/** 残高不足（HTTP 402）で開くクレジット購入ダイアログの状態。 */
export const creditPurchaseDialog = writable(initialState)

export function openCreditPurchaseDialog(payload = {}) {
  creditPurchaseDialog.set({
    open: true,
    balance: Number(payload.balance ?? 0),
    reason: payload.reason || '',
    hasSubscription: Boolean(payload.has_subscription),
  })
}

export function closeCreditPurchaseDialog() {
  creditPurchaseDialog.update((state) => ({ ...state, open: false }))
}

/** API の 402 応答本文から insufficient_credits の payload を取り出す（該当しなければ null）。 */
export function extractInsufficientCreditsPayload(data) {
  if (data?.code === 'insufficient_credits') return data
  if (data?.detail?.code === 'insufficient_credits') return data.detail
  return null
}
