import { browser } from '$app/environment'

const DEFAULT_CAPACITOR_REDIRECT_URI = 'com.techdrill.app://auth/google/callback'

export function getCapacitor() {
  if (!browser) return null
  return /** @type {any} */ (window).Capacitor || null
}

export function isCapacitorApp() {
  return Boolean(getCapacitor()?.isNativePlatform?.())
}

export function getCapacitorPlugin(name) {
  return getCapacitor()?.Plugins?.[name] || null
}

export function getGoogleRedirectUri() {
  if (!browser) return ''

  const configuredRedirectUri = import.meta.env.VITE_GOOGLE_REDIRECT_URI?.trim()
  if (configuredRedirectUri) {
    return configuredRedirectUri
  }

  if (isCapacitorApp()) {
    return DEFAULT_CAPACITOR_REDIRECT_URI
  }

  return `${window.location.origin}/auth/google/callback`
}

export function isGoogleOAuthCallbackUrl(url) {
  try {
    const parsedUrl = new URL(url)
    return parsedUrl.pathname === '/auth/google/callback'
  } catch {
    return false
  }
}
