const DETAIL_KEYS = {
  'Email verification is required before purchase': 'billing.emailVerificationRequiredError',
  'Subscription already exists': 'billing.alreadySubscribedError',
  'No billing account': 'billing.noBillingAccountError',
  'Plan not found': 'billing.notFoundError',
  'Credit pack not found': 'billing.notFoundError',
}

/**
 * Checkout / Portal の失敗を i18n キーへ寄せる。該当しなければ fallbackKey。
 * @param {any} error
 * @param {string} fallbackKey
 */
export function billingErrorKey(error, fallbackKey) {
  const detail = error?.response?.data?.detail
  return (typeof detail === 'string' && DETAIL_KEYS[detail]) || fallbackKey
}
