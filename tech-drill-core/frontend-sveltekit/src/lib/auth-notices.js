const ACCOUNT_DELETED_NOTICE_KEY = 'tech-drill.auth-notice.account-deleted'
const accountDeletedHandledErrors = new WeakSet()
let accountDeletedRedirecting = false

function hasSessionStorage() {
  return typeof window !== 'undefined' && Boolean(window.sessionStorage)
}

export function markAccountDeletedNotice() {
  if (!hasSessionStorage()) return

  window.sessionStorage.setItem(ACCOUNT_DELETED_NOTICE_KEY, '1')
}

export function consumeAccountDeletedNotice() {
  if (!hasSessionStorage()) return false

  const shouldShow = window.sessionStorage.getItem(ACCOUNT_DELETED_NOTICE_KEY) === '1'
  window.sessionStorage.removeItem(ACCOUNT_DELETED_NOTICE_KEY)
  return shouldShow
}

export function isAccountDeletedError(error) {
  const data = error?.response?.data
  if (data?.detail === 'account_deleted') return true
  if (typeof data === 'string') {
    if (data === 'account_deleted') return true
    try {
      return JSON.parse(data)?.detail === 'account_deleted'
    } catch {
      return /["']?detail["']?\s*:\s*["']account_deleted["']/.test(data)
    }
  }
  return false
}

export function isAccountDeletedHandled(error) {
  return typeof error === 'object' && error !== null && accountDeletedHandledErrors.has(error)
}

export async function redirectAfterAccountDeleted(clearAuthTokens, error = null) {
  if (isAccountDeletedHandled(error)) return

  if (typeof error === 'object' && error !== null) {
    accountDeletedHandledErrors.add(error)
  }

  if (accountDeletedRedirecting) return
  accountDeletedRedirecting = true

  try {
    await clearAuthTokens()
    markAccountDeletedNotice()

    if (typeof window === 'undefined') return

    const event = new CustomEvent('tech-drill:account-deleted', { cancelable: true })
    const shouldFallback = window.dispatchEvent(event)
    if (shouldFallback) {
      window.location.href = '/login'
    }
  } finally {
    accountDeletedRedirecting = false
  }
}
