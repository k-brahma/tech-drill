import api, { clearAuthTokens, refreshTokensSingleFlight, serverLogout } from './api.js'
import {
  isAccountDeletedError,
  isAccountDeletedHandled,
  redirectAfterAccountDeleted,
} from './auth-notices.js'
import { ensureAuthStorageReady, getAuthStorage } from './auth-storage.js'
import { writable } from 'svelte/store'
import { jwtDecode } from 'jwt-decode'

// =============================================================================
// Svelteストア: アプリ全体で共有される状態管理
// =============================================================================

/**
 * ユーザー情報を格納するストア
 * - null: 未ログイン状態
 * - オブジェクト: ログイン済みユーザーの詳細情報
 * 使用例: $user でアクセス、user.set(data) で更新
 */
export const user = writable(null)

/**
 * 認証状態を管理するストア（true/false）
 * - true: ログイン済み
 * - false: 未ログイン
 * 使用例: $isAuthenticated でアクセス
 * この値が変更されると、すべてのコンポーネントが自動的に再描画される！
 */
export const isAuthenticated = writable(false)

// =============================================================================
// AuthService: 認証に関するすべての処理を管理するクラス
// =============================================================================
class AuthService {
  constructor() {
    this.refreshTimer = null
    if (typeof document !== 'undefined') {
      // タブがスリープしている間はタイマーが確実には動かないので、復帰時に再確認する。
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState !== 'visible') return
        const accessToken = getAuthStorage().getAccessToken()
        // メモリに access が無いタブは、そもそも維持すべきセッションを持たない。
        if (!accessToken) return
        this.scheduleTokenRefresh()
        let remaining = 0
        try {
          remaining = jwtDecode(accessToken).exp * 1000 - Date.now()
        } catch {
          // 壊れた access トークンも refresh が必要。
        }
        if (!Number.isFinite(remaining) || remaining < 5 * 60 * 1000) {
          this.refreshToken().catch(() => {})
        }
      })
    }
  }

  /**
   * アクセストークンの自動リフレッシュをスケジュール
   * 残り有効期間の85%の時点でリフレッシュする（最短でも1分後）。
   * access トークンを復号できない場合（一時的失敗の直後など）は1分後に再試行する。
   */
  scheduleTokenRefresh() {
    clearTimeout(this.refreshTimer)
    this.refreshTimer = null
    if (!getAuthStorage().canRefresh()) return

    let refreshTime = 60000
    try {
      const decoded = jwtDecode(getAuthStorage().getAccessToken())
      const remaining = (decoded.exp || 0) * 1000 - Date.now()
      if (Number.isFinite(remaining)) refreshTime = Math.max(remaining * 0.85, 60000)
    } catch {
      // 1分後の再試行のままにする。
    }

    console.log(`Scheduling token refresh in ${Math.round(refreshTime / 1000 / 60)} minutes`)

    this.refreshTimer = setTimeout(() => {
      this.refreshToken().catch(() => {})
    }, refreshTime)
  }

  /**
   * トークンをリフレッシュ
   * トークンの保存は api.js の single-flight（ロック内）だけが行う。
   */
  async refreshToken({ redirectOnFailure = true } = {}) {
    await ensureAuthStorageReady()

    try {
      // api.js の single-flight を共有し、interceptor 経路との二重 refresh を防ぐ。
      const data = await refreshTokensSingleFlight()
      this.scheduleTokenRefresh()
      await this.fetchUser({ _skipAuthRedirect: !redirectOnFailure })
      return data
    } catch (error) {
      if (isAccountDeletedError(error)) {
        user.set(null)
        isAuthenticated.set(false)
        if (!isAccountDeletedHandled(error)) {
          await redirectAfterAccountDeleted(() => getAuthStorage().clearAuthTokens(), error)
        }
        throw error
      }
      // セッション無効のときだけログインへ送る。ローカルの後始末は single-flight 側で済んでいる。
      // ネット断・5xx・429 ではトークンも状態も保持したまま、あとで再試行する。
      if (error.sessionInvalid && redirectOnFailure && window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
      throw error
    }
  }

  /**
   * サーバーを呼ばずにローカルのセッションだけ捨てる。
   * refresh が拒否されたときの後始末はこれだけを行う（serverLogout は呼ばない）。
   */
  async clearLocalSession() {
    clearTimeout(this.refreshTimer)
    this.refreshTimer = null
    await clearAuthTokens()
    user.set(null)
    isAuthenticated.set(false)
  }

  /**
   * ログイン処理
   * @param {string} email - メールアドレス
   * @param {string} password - パスワード
   * @returns {Promise} - API レスポンス
   */
  async login(email, password) {
    try {
      // 1. API でログイン認証
      const response = await api.post('/auth/login', { email, password })
      await this.finalizeAuthentication(response.data)
      return response.data
    } catch (error) {
      // エラーはコンポーネント側でハンドリング
      throw error
    }
  }

  /**
   * メール確認処理
   * @param {string} token - メール確認トークン
   * @returns {Promise} - API レスポンス
   */
  async verifyEmail(token) {
    try {
      const response = await api.post(`/auth/verify-email/${token}`)
      return response.data
    } catch (error) {
      throw error
    }
  }

  /**
   * Google OAuth認証処理
   * @param {string} credential - GoogleのJWTクレデンシャル
   * @returns {Promise} - API レスポンス
   */
  async googleAuth(credential) {
    try {
      // 1. Googleクレデンシャルをバックエンドに送信
      const response = await api.post('/auth/google', { credential })
      await this.finalizeAuthentication(response.data)
      return response.data
    } catch (error) {
      throw error
    }
  }

  /**
   * 現在ログイン中のユーザー情報を取得
   * - APIからユーザー詳細を取得
   * - 取得成功時: ストアを更新してisAuthenticated = true
   * - 認証エラー時: ストアをクリア。一時的な通信障害では状態を保持する
   */
  async fetchUser(config = {}) {
    try {
      // 1. 認証付きでユーザー情報APIを呼び出し
      // （api.js のインターセプターが自動的にトークンを付与）
      const response = await api.get('/auth/me', config)

      // 2. 🎯 ここがSvelteの魔法！ストア更新
      user.set(response.data) // ユーザー情報をストアに保存
      isAuthenticated.set(true) // 認証状態をtrueに設定

      // この瞬間、アプリ全体の $user, $isAuthenticated が自動更新される！
      return response.data
    } catch (error) {
      // 3. 認証エラーのときだけログアウト状態にする。
      //    ネット断・5xx のような一時的失敗では既存の認証状態を保つ。
      if (error.response?.status === 401 || error.sessionInvalid) {
        user.set(null)
        isAuthenticated.set(false)
      }
      throw error
    }
  }

  async finalizeAuthentication(data) {
    await ensureAuthStorageReady()
    const { access, refresh } = data
    await getAuthStorage().setAuthTokens(access, refresh)
    this.scheduleTokenRefresh()
    await this.fetchUser()
    return data
  }

  /**
   * ログアウト処理
   * - サーバー側で refresh トークンを失効（blacklist）させる
   * - トークンを現在の auth storage から削除
   * - ストアをクリア
   * - トップページ（ランディング）にリダイレクト
   */
  async logout() {
    // 1. リフレッシュタイマーをクリア
    if (this.refreshTimer) {
      clearTimeout(this.refreshTimer)
      this.refreshTimer = null
    }

    // 2. サーバー側で refresh を失効させる（ローカル削除前に、まだトークンがあるうちに）。
    //    ベストエフォート: 失敗してもローカルログアウトは続行する。
    //    明示的なログアウトだけがここを通る（refresh 失敗からは呼ばない）。
    await serverLogout()

    // 3. トークンとストアをクリア（アプリ全体が即座に未認証状態に！）
    await this.clearLocalSession()

    // 4. トップページ（ランディング）へ強制移動
    window.location.href = '/'
  }

  /**
   * 認証状態をチェック
   * - Cookieにトークンがあるか確認
   * - access_tokenがあれば fetchUser() でユーザー情報を取得
   * - access_tokenがなくてもrefresh_tokenがあればリフレッシュを試みる
   *
   * @returns {Promise<boolean>} - 認証状態
   *
   * 使用場面: アプリ起動時（App.svelte の onMount）
   */
  async checkAuth() {
    await ensureAuthStorageReady()
    const storage = getAuthStorage()

    try {
      if (storage.getAccessToken()) {
        // リダイレクトは各ページ（+layout.svelte の route guard）に任せる。
        await this.fetchUser({ _skipAuthRedirect: true })
      } else {
        // Web では access トークンはメモリだけなので、ページ読み込みは必ずここを通る。
        // httpOnly の refresh Cookie がまだ生きているかをサーバーに問い合わせる。
        if (!storage.canRefresh()) return false
        await this.refreshToken({ redirectOnFailure: false })
      }
      this.scheduleTokenRefresh()
      return true
    } catch {
      // 失敗してもここではリダイレクトしない（一時的失敗で状態を壊さないため）。
      return false
    }
  }
}

// =============================================================================
// シングルトンパターン: アプリ全体で同一のインスタンスを使用
// =============================================================================
export const authService = new AuthService()

// =============================================================================
// 🎯 Svelteストアの使い方まとめ
// =============================================================================
/*
コンポーネント内での使用例:

<script>
  import { user, isAuthenticated, authService } from './lib/auth.js';
  
  // ストアの値にアクセス（$マークでリアクティブ）
  $: console.log('ユーザー:', $user);
  $: console.log('認証状態:', $isAuthenticated);
</script>

{#if $isAuthenticated}
  <p>ようこそ、{$user.full_name}さん！</p>
  <button on:click={authService.logout}>ログアウト</button>
{:else}
  <p>ログインしてください</p>
{/if}

重要ポイント:
- $ マークを付けると、ストアの値が変更時に自動再描画
- user.set() や isAuthenticated.set() でストア更新
- 一箇所で更新すると、すべてのコンポーネントに即座に反映
*/
