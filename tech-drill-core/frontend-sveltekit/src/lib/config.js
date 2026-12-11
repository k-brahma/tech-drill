export const JWT_CONFIG = {
  ACCESS_TOKEN_LIFETIME_MINUTES: parseInt(
    import.meta.env.VITE_JWT_ACCESS_TOKEN_LIFETIME_MINUTES || '480'
  ),
  REFRESH_TOKEN_LIFETIME_DAYS: parseInt(
    import.meta.env.VITE_JWT_REFRESH_TOKEN_LIFETIME_DAYS || '30'
  ),
}

export function getAccessTokenCookieOptions() {
  const expirationDate = new Date()
  expirationDate.setMinutes(expirationDate.getMinutes() + JWT_CONFIG.ACCESS_TOKEN_LIFETIME_MINUTES)
  /** @type {'lax' | 'strict'} */
  const sameSite = window.location.hostname === 'localhost' ? 'lax' : 'strict'

  return {
    expires: expirationDate,
    path: '/',
    sameSite,
    secure: window.location.protocol === 'https:',
  }
}

export function getRefreshTokenCookieOptions() {
  const expirationDate = new Date()
  expirationDate.setDate(expirationDate.getDate() + JWT_CONFIG.REFRESH_TOKEN_LIFETIME_DAYS)
  /** @type {'lax' | 'strict'} */
  const sameSite = window.location.hostname === 'localhost' ? 'lax' : 'strict'

  return {
    expires: expirationDate,
    path: '/',
    sameSite,
    secure: window.location.protocol === 'https:',
  }
}
