import api from '$lib/api.js'

/** 課金 API（/api/billing/）のクライアント。 */
export const billingService = {
  async getStatus() {
    const response = await api.get('/billing/status/')
    return response.data
  },

  async getBalance() {
    const response = await api.get('/billing/balance/')
    return response.data
  },

  /** 月額プランの Stripe Checkout を作り、その URL を返す。 */
  async createSubscriptionCheckout(planCode) {
    const response = await api.post('/billing/checkout/subscription/', { plan_code: planCode })
    return response.data.url
  },

  /** クレジットパックの Stripe Checkout を作り、その URL を返す。 */
  async createPackCheckout(packCode) {
    const response = await api.post('/billing/checkout/pack/', { pack_code: packCode })
    return response.data.url
  },

  /** 自分の Stripe Customer Portal を開く URL を返す。 */
  async createPortalSession() {
    const response = await api.post('/billing/portal/')
    return response.data.url
  },
}

/** Stripe のページへ移動する（テストで差し替えやすいよう 1 箇所にまとめる）。 */
export function redirectToStripe(url) {
  window.location.assign(url)
}
