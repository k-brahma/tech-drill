import { browser } from '$app/environment'
import { getCapacitorPlugin, isCapacitorApp } from './platform.js'

const ACCESS_TOKEN_KEY = 'tech-drill.auth.access-token'
const REFRESH_TOKEN_KEY = 'tech-drill.auth.refresh-token'
const E2E_AUTH_CLEARED_KEY = 'tech-drill.e2e.auth-cleared'

let browserAccessToken = ''

function deleteLegacyCookie(name) {
  document.cookie = `${name}=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT`
}

function getE2EAccessToken() {
  if (!import.meta.env.DEV || !browser) return ''
  return window['__TECH_DRILL_E2E_ACCESS_TOKEN__'] || ''
}

function getCapacitorTokenStoragePlugin() {
  const secureStorage = getCapacitorPlugin('SecureStoragePlugin')
  if (
    secureStorage &&
    typeof secureStorage.get === 'function' &&
    typeof secureStorage.set === 'function' &&
    typeof secureStorage.remove === 'function'
  ) {
    return {
      type: 'secure-storage',
      get: async (key) => {
        try {
          const result = await secureStorage.get({ key })
          return result?.value || ''
        } catch {
          return ''
        }
      },
      set: (key, value) => secureStorage.set({ key, value }),
      remove: (key) => secureStorage.remove({ key }),
    }
  }

  const preferences = getCapacitorPlugin('Preferences')
  if (
    preferences &&
    typeof preferences.get === 'function' &&
    typeof preferences.set === 'function' &&
    typeof preferences.remove === 'function'
  ) {
    return {
      type: 'preferences',
      get: async (key) => {
        const result = await preferences.get({ key })
        return result?.value || ''
      },
      set: (key, value) => preferences.set({ key, value }),
      remove: (key) => preferences.remove({ key }),
    }
  }

  return null
}

export class BrowserAuthStorage {
  async setAuthTokens(access, refresh) {
    if (!browser) return
    browserAccessToken = access || ''
    if (import.meta.env.DEV) {
      window.sessionStorage.removeItem(E2E_AUTH_CLEARED_KEY)
    }
    deleteLegacyCookie('access_token')
    deleteLegacyCookie('refresh_token')
  }

  getAccessToken() {
    if (!browser) return ''
    return browserAccessToken || getE2EAccessToken()
  }

  getRefreshToken() {
    return ''
  }

  canRefresh() {
    return browser
  }

  async clearAuthTokens() {
    if (!browser) return
    browserAccessToken = ''
    if (import.meta.env.DEV) {
      window.sessionStorage.setItem(E2E_AUTH_CLEARED_KEY, '1')
      delete window['__TECH_DRILL_E2E_ACCESS_TOKEN__']
    }
    deleteLegacyCookie('access_token')
    deleteLegacyCookie('refresh_token')
  }
}

export class CapacitorAuthStorage {
  constructor() {
    this.accessToken = ''
    this.refreshToken = ''
    this.hydrationPromise = null
    this.isHydrated = false
  }

  async hydrate() {
    if (!browser || this.isHydrated) return
    if (this.hydrationPromise) return this.hydrationPromise

    this.hydrationPromise = (async () => {
      const tokenStorage = getCapacitorTokenStoragePlugin()
      if (!tokenStorage) {
        this.accessToken = window.localStorage.getItem(ACCESS_TOKEN_KEY) || ''
        this.refreshToken = window.localStorage.getItem(REFRESH_TOKEN_KEY) || ''
        this.isHydrated = true
        this.hydrationPromise = null
        return
      }

      const [accessToken, refreshToken] = await Promise.all([
        tokenStorage.get(ACCESS_TOKEN_KEY),
        tokenStorage.get(REFRESH_TOKEN_KEY),
      ])

      this.accessToken = accessToken || ''
      this.refreshToken = refreshToken || ''
      this.isHydrated = true
      this.hydrationPromise = null
    })()

    return this.hydrationPromise
  }

  async setAuthTokens(access, refresh) {
    this.accessToken = access || ''
    this.refreshToken = refresh || ''
    this.isHydrated = true

    const tokenStorage = getCapacitorTokenStoragePlugin()
    if (tokenStorage) {
      await Promise.all([
        tokenStorage.set(ACCESS_TOKEN_KEY, this.accessToken),
        tokenStorage.set(REFRESH_TOKEN_KEY, this.refreshToken),
      ])
      return
    }

    if (!browser) return
    window.localStorage.setItem(ACCESS_TOKEN_KEY, this.accessToken)
    window.localStorage.setItem(REFRESH_TOKEN_KEY, this.refreshToken)
  }

  getAccessToken() {
    return this.accessToken
  }

  getRefreshToken() {
    return this.refreshToken
  }

  canRefresh() {
    return Boolean(this.refreshToken)
  }

  async clearAuthTokens() {
    this.accessToken = ''
    this.refreshToken = ''
    this.isHydrated = true

    const tokenStorage = getCapacitorTokenStoragePlugin()
    if (tokenStorage) {
      await Promise.all([
        tokenStorage.remove(ACCESS_TOKEN_KEY),
        tokenStorage.remove(REFRESH_TOKEN_KEY),
      ])
      return
    }

    if (!browser) return
    window.localStorage.removeItem(ACCESS_TOKEN_KEY)
    window.localStorage.removeItem(REFRESH_TOKEN_KEY)
  }
}

function isValidAuthStorage(storage) {
  return Boolean(
    storage &&
    typeof storage.setAuthTokens === 'function' &&
    typeof storage.getAccessToken === 'function' &&
    typeof storage.getRefreshToken === 'function' &&
    typeof storage.canRefresh === 'function' &&
    typeof storage.clearAuthTokens === 'function'
  )
}

export function createBrowserAuthStorage() {
  return new BrowserAuthStorage()
}

export function createCapacitorAuthStorage() {
  return new CapacitorAuthStorage()
}

function createDefaultAuthStorage() {
  if (isCapacitorApp()) {
    return createCapacitorAuthStorage()
  }

  return createBrowserAuthStorage()
}

export let authStorage = createDefaultAuthStorage()

export function getAuthStorage() {
  return authStorage
}

export async function ensureAuthStorageReady() {
  if ('hydrate' in authStorage && typeof authStorage.hydrate === 'function') {
    await authStorage.hydrate()
  }

  return authStorage
}

export function setAuthStorage(storage) {
  if (!isValidAuthStorage(storage)) {
    throw new Error('Invalid auth storage implementation')
  }

  authStorage = storage
  return authStorage
}

export function resetAuthStorage() {
  authStorage = createDefaultAuthStorage()
  return authStorage
}
