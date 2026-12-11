/** 金額（最小通貨単位）を表示用に整形する。JPY なら円のまま。 */
export function formatMoney(amountMinor, currency = 'jpy', locale = 'ja') {
  const code = (currency || 'jpy').toUpperCase()
  const digits = new Intl.NumberFormat('en', {
    style: 'currency',
    currency: code,
  }).resolvedOptions().maximumFractionDigits ?? 0
  const value = (amountMinor ?? 0) / 10 ** digits
  return new Intl.NumberFormat(locale === 'en' ? 'en-US' : 'ja-JP', {
    style: 'currency',
    currency: code,
  }).format(value)
}

export function formatCredits(value, locale = 'ja') {
  return new Intl.NumberFormat(locale === 'en' ? 'en-US' : 'ja-JP').format(value ?? 0)
}

export function formatDate(value, locale = 'ja') {
  if (!value) return ''
  return new Intl.DateTimeFormat(locale === 'en' ? 'en-US' : 'ja-JP', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  }).format(new Date(value))
}

export function formatDateTime(value, locale = 'ja') {
  if (!value) return ''
  return new Intl.DateTimeFormat(locale === 'en' ? 'en-US' : 'ja-JP', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}
