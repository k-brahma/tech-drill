import { getErrorMessage } from './errorHandler.js'
import { t } from './i18n.js'

const FETCH_NETWORK_ERROR_PATTERN =
  /Failed to fetch|Load failed|NetworkError when attempting to fetch resource/i

const AUTH_ERROR_RULES = [
  { pattern: /^Invalid credentials$/i, key: 'auth.invalidCredentials' },
  { pattern: /^Account is inactive$/i, key: 'auth.accountInactive' },
  {
    pattern: /^Please verify your email before logging in$/i,
    key: 'auth.verifyEmailBeforeLogin',
  },
  {
    pattern: /^Invalid verification code$/i,
    key: 'auth.mfaInvalidCode',
  },
  {
    pattern: /^Invalid code$/i,
    key: 'auth.mfaInvalidCode',
  },
  {
    pattern: /^Code expired$/i,
    key: 'auth.mfaSessionExpired',
  },
  {
    pattern: /^Invalid or expired token$/i,
    key: 'auth.mfaSessionExpired',
  },
  {
    pattern: /^Invalid token$/i,
    key: 'auth.mfaSessionExpired',
  },
  {
    pattern: /^Invalid request$/i,
    key: 'auth.mfaSessionExpired',
  },
  {
    pattern: /Too many attempts/i,
    key: 'auth.tooManyAttempts',
  },
  {
    pattern: /^No authorization code received$/i,
    key: 'auth.googleMissingCode',
  },
  {
    pattern: /^Please allow popups for this site to use Google login$/i,
    key: 'auth.googlePopupBlocked',
  },
  {
    pattern: /^Failed to open Google login$/i,
    key: 'auth.googleOpenFailed',
  },
  {
    pattern: /^Google OAuth not configured$/i,
    key: 'auth.googleStartFailed',
  },
  {
    pattern: /^Failed to initiate Google login$/i,
    key: 'auth.googleStartFailed',
  },
  {
    pattern: /^Failed to process OAuth response$/i,
    key: 'auth.googleCompleteFailed',
  },
  {
    pattern: /^Failed to complete Google login$/i,
    key: 'auth.googleCompleteFailed',
  },
  {
    pattern: /^Failed to complete Google authentication:/i,
    key: 'auth.googleCompleteFailed',
  },
  {
    pattern: /^Authentication error:/i,
    key: 'auth.googleCompleteFailed',
  },
]

function extractStatus(error) {
  return error?.response?.status ?? error?.status ?? null
}

function extractMessage(error) {
  if (typeof error === 'string') {
    return error
  }

  return (
    error?.response?.data?.detail ??
    error?.response?.data?.message ??
    error?.response?.data?.error ??
    error?.detail ??
    error?.message ??
    ''
  )
}

function isFetchNetworkError(error) {
  if (!error) return false

  const message = extractMessage(error)
  return error.name === 'TypeError' && FETCH_NETWORK_ERROR_PATTERN.test(message)
}

function findMatchingKey(message) {
  if (!message) return null

  const matchedRule = AUTH_ERROR_RULES.find(({ pattern }) => pattern.test(message))
  return matchedRule?.key ?? null
}

export function createHttpError(status, data = {}) {
  const normalizedData =
    typeof data === 'string' ? { detail: data } : data && typeof data === 'object' ? data : {}

  return {
    response: {
      status,
      data: normalizedData,
    },
  }
}

export async function parseApiResponseData(response) {
  if (response.status === 204) {
    return {}
  }

  const contentType = response.headers.get('content-type') || ''

  if (contentType.includes('application/json')) {
    try {
      return await response.json()
    } catch {
      return {}
    }
  }

  const text = (await response.text()).trim()
  if (!text || text.startsWith('<!DOCTYPE') || text.startsWith('<html')) {
    return {}
  }

  try {
    return JSON.parse(text)
  } catch {
    return { detail: text }
  }
}

export function getAuthErrorKey(error, context = 'login') {
  const status = extractStatus(error)
  const message = extractMessage(error)
  const matchedKey = findMatchingKey(message)

  if (matchedKey) {
    return matchedKey
  }

  if (
    isFetchNetworkError(error) ||
    error?.code === 'ERR_NETWORK' ||
    message === 'Network Error' ||
    status === 502 ||
    status === 503 ||
    status === 504
  ) {
    return 'auth.serverUnavailable'
  }

  if (status === 500) {
    return 'auth.serverError'
  }

  if (status === 429) {
    return 'auth.tooManyAttempts'
  }

  if (context === 'mfa' && status === 401 && !message) {
    return 'auth.mfaSessionExpired'
  }

  if (context === 'login' && status === 401) {
    return 'auth.invalidCredentials'
  }

  if (context === 'googleInit') {
    return 'auth.googleStartFailed'
  }

  if (context === 'googleCallback') {
    return 'auth.googleCompleteFailed'
  }

  return null
}

export function getAuthErrorMessage(locale, error, context = 'login') {
  const errorKey = getAuthErrorKey(error, context)
  if (errorKey) {
    return t(locale, errorKey)
  }

  const message = extractMessage(error)
  if (context === 'mfa' && message) {
    return message
  }

  return getErrorMessage(error)
}
