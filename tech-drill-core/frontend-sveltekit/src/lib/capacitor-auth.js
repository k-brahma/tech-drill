import { browser } from '$app/environment'
import { authService } from './auth.js'
import { OAuthService } from './oauth.js'
import { getCapacitorPlugin, isCapacitorApp, isGoogleOAuthCallbackUrl } from './platform.js'

let removeCapacitorListeners = null

/**
 * @param {{ onSuccess?: (result: { ok: boolean; errorKey: string | null }) => void | Promise<void>, onError?: (message: string) => void }} [options]
 */
export async function installCapacitorAuthListener({ onSuccess, onError } = {}) {
  if (!browser || !isCapacitorApp() || removeCapacitorListeners) {
    return removeCapacitorListeners || (() => {})
  }

  const appPlugin = getCapacitorPlugin('App')
  if (!appPlugin?.addListener) {
    return () => {}
  }

  const appUrlListener = await appPlugin.addListener('appUrlOpen', async ({ url }) => {
    if (!url || !isGoogleOAuthCallbackUrl(url)) {
      return
    }

    try {
      const result = await OAuthService.completeGoogleLoginFromUrl(url)
      if (!result.ok) {
        onError?.(result.error || 'Failed to complete Google login')
        return
      }

      const browserPlugin = getCapacitorPlugin('Browser')
      if (browserPlugin?.close) {
        await browserPlugin.close()
      }

      onSuccess?.(result)
    } catch (error) {
      onError?.(error?.message || 'Failed to complete Google login')
    }
  })

  const appStateListener = await appPlugin.addListener('appStateChange', async ({ isActive }) => {
    if (!isActive) {
      return
    }

    try {
      await authService.checkAuth()
    } catch (error) {
      console.error('Failed to restore auth state after app resume:', error)
    }
  })

  removeCapacitorListeners = () => {
    appUrlListener.remove?.()
    appStateListener.remove?.()
    removeCapacitorListeners = null
  }

  return removeCapacitorListeners
}
