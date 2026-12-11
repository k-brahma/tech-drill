import api from './api.js'
import { getAuthErrorKey } from './auth-error.js'
import { authService } from './auth.js'
import {
  getCapacitorPlugin,
  getGoogleRedirectUri,
  isCapacitorApp,
  isGoogleOAuthCallbackUrl,
} from './platform.js'

/**
 * OAuth認証サービス
 * Google OAuth処理を管理
 */
export class OAuthService {
  // ポップアップウィンドウの設定
  static POPUP_CONFIG = {
    width: 500,
    height: 600,
    features: 'toolbar=no,menubar=no,location=no,status=no',
  }

  /**
   * Google OAuthログインを開始
   * @param {Function} onSuccess - 成功時のコールバック
   * @param {Function} onError - エラー時のコールバック
   * @returns {Promise<void>}
   */
  static async initiateGoogleLogin(onSuccess, onError) {
    try {
      // バックエンドからGoogle OAuth URLを取得
      const response = await api.get('/auth/google/login', {
        params: {
          redirect_uri: getGoogleRedirectUri(),
        },
      })

      if (response.data.error) {
        throw new Error(response.data.error)
      }

      const authUrl = response.data.auth_url

      if (isCapacitorApp()) {
        await this.openNativeOAuth(authUrl, onError)
        return
      }

      await this.openOAuthPopup(authUrl, onSuccess, onError)
    } catch (error) {
      const errorMessage = this.resolveGoogleInitError(error)
      onError(errorMessage)
    }
  }

  static async openNativeOAuth(authUrl, onError) {
    const browserPlugin = getCapacitorPlugin('Browser')

    if (browserPlugin?.open) {
      await browserPlugin.open({ url: authUrl })
      return
    }

    if (typeof window !== 'undefined') {
      window.location.href = authUrl
      return
    }

    onError('auth.googleOpenFailed')
  }

  static resolveGoogleInitError(error) {
    return getAuthErrorKey(error, 'googleInit')
  }

  /**
   * OAuthポップアップウィンドウを開いて認証処理を実行
   * @param {string} authUrl - OAuth認証URL
   * @param {Function} onSuccess - 成功時のコールバック
   * @param {Function} onError - エラー時のコールバック
   * @returns {Promise<void>}
   */
  static async openOAuthPopup(authUrl, onSuccess, onError) {
    // ポップアップウィンドウの位置を計算
    const { width, height } = this.POPUP_CONFIG
    const left = window.screen.width / 2 - width / 2
    const top = window.screen.height / 2 - height / 2

    // ポップアップウィンドウを開く
    const popup = window.open(
      authUrl,
      'google-oauth',
      `width=${width},height=${height},left=${left},top=${top},${this.POPUP_CONFIG.features}`
    )

    // ポップアップがブロックされた場合の処理
    if (!popup || popup.closed) {
      onError('auth.googlePopupBlocked')
      return
    }

    // メッセージリスナーを設定
    const cleanup = this.setupMessageListener(onSuccess, onError)

    // ポップアップの状態を監視
    this.monitorPopup(popup, cleanup)
  }

  /**
   * OAuth完了メッセージのリスナーを設定
   * @param {Function} onSuccess - 成功時のコールバック
   * @param {Function} onError - エラー時のコールバック
   * @returns {Function} - クリーンアップ関数
   */
  static setupMessageListener(onSuccess, onError) {
    const handleMessage = (event) => {
      // セキュリティ: オリジンチェック
      if (event.origin !== window.location.origin) {
        console.warn('Unauthorized origin for OAuth callback:', event.origin)
        return
      }

      // OAuth成功時の処理
      if (event.data.type === 'oauth-success') {
        try {
          // 必要なデータが揃っているかチェック
          if (!event.data.access || !event.data.refresh || !event.data.user) {
            throw new Error('Invalid OAuth response data')
          }

          onSuccess({
            access: event.data.access,
            refresh: event.data.refresh,
            user: event.data.user,
          })
        } catch (error) {
          onError('auth.googleCompleteFailed')
        }
      }
      // OAuth失敗時の処理
      else if (event.data.type === 'oauth-error') {
        const errorKey = event.data.errorKey || event.data.error || 'auth.googleCompleteFailed'
        onError(errorKey)
      }
    }

    // イベントリスナーを追加
    window.addEventListener('message', handleMessage)

    // クリーンアップ関数を返す
    return () => {
      window.removeEventListener('message', handleMessage)
    }
  }

  static hasOAuthOpener() {
    return !!(window.opener && !window.opener.closed)
  }

  static postOAuthSuccess(data) {
    if (!this.hasOAuthOpener()) return
    window.opener.postMessage(
      {
        type: 'oauth-success',
        access: data.access,
        refresh: data.refresh,
        user: data.user,
      },
      window.location.origin
    )
  }

  static postOAuthError(errorKey) {
    if (!this.hasOAuthOpener()) return
    window.opener.postMessage(
      {
        type: 'oauth-error',
        errorKey,
      },
      window.location.origin
    )
  }

  static async completeGoogleLogin(searchParams, fallbackPath = '/drill', redirectUri = '') {
    const code = searchParams.get('code')
    const state = searchParams.get('state')

    if (!code) {
      const errorKey = 'auth.googleMissingCode'
      this.postOAuthError(errorKey)
      return { ok: false, errorKey }
    }

    try {
      const payload = { code }
      if (state) {
        payload.state = state
      }
      payload.redirect_uri = redirectUri || getGoogleRedirectUri()

      const response = await api.post('/auth/google/callback', payload)
      const authData = response.data

      if (this.hasOAuthOpener()) {
        this.postOAuthSuccess(authData)
        window.close()
        return { ok: true, errorKey: '' }
      }

      await authService.finalizeAuthentication(authData)
      window.location.href = fallbackPath
      return { ok: true, errorKey: '' }
    } catch (error) {
      const errorKey = getAuthErrorKey(error, 'googleCallback')
      this.postOAuthError(errorKey)
      return { ok: false, errorKey }
    }
  }

  static async completeGoogleLoginFromUrl(url, fallbackPath = '/drill') {
    if (!isGoogleOAuthCallbackUrl(url)) {
      return { ok: false, errorKey: 'auth.googleCompleteFailed' }
    }

    const parsedUrl = new URL(url)
    return this.completeGoogleLogin(
      parsedUrl.searchParams,
      fallbackPath,
      `${parsedUrl.protocol}//${parsedUrl.host}${parsedUrl.pathname}`
    )
  }

  /**
   * ポップアップウィンドウの状態を監視
   * @param {Window} popup - ポップアップウィンドウ
   * @param {Function} cleanup - クリーンアップ関数
   */
  static monitorPopup(popup, cleanup) {
    const checkPopup = setInterval(() => {
      try {
        // ポップアップが閉じられた場合の処理
        if (popup && popup.closed) {
          clearInterval(checkPopup)
          cleanup()
        }
      } catch (error) {
        // Cross-origin制限によりpopup.closedにアクセスできない場合
        // postMessageで通信が行われるのでエラーは無視
      }
    }, 1000)

    // 5分後にタイムアウト
    setTimeout(
      () => {
        if (popup && !popup.closed) {
          popup.close()
        }
        clearInterval(checkPopup)
        cleanup()
      },
      5 * 60 * 1000
    ) // 5分
  }
}
