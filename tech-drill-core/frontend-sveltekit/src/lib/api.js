import axios from 'axios'
import { jwtDecode } from 'jwt-decode'
import { isAccountDeletedError, redirectAfterAccountDeleted } from './auth-notices.js'
import { getAuthStorage } from './auth-storage.js'
import { authService } from './auth.js'
import { isCapacitorApp } from './platform.js'
import {
  extractInsufficientCreditsPayload,
  openCreditPurchaseDialog,
} from './stores/creditPurchaseDialog.js'

export function getApiBaseUrl() {
  if (import.meta.env.VITE_API_BASE_URL) {
    return import.meta.env.VITE_API_BASE_URL
  }

  if (isCapacitorApp()) {
    return import.meta.env.VITE_CAPACITOR_API_BASE_URL || 'http://10.0.2.2:17800/api'
  }

  return import.meta.env.VITE_API_BASE_URL || '/api'
}

const api = axios.create({
  baseURL: getApiBaseUrl(),
  // Web では refresh トークンは /api/auth/ スコープの httpOnly Cookie なので、
  // 認証系リクエストには必ず Cookie を載せる。
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
})

export async function setAuthTokens(access, refresh) {
  await getAuthStorage().setAuthTokens(access, refresh)
}

export function getAccessToken() {
  return getAuthStorage().getAccessToken()
}

export function getRefreshToken() {
  return getAuthStorage().getRefreshToken()
}

export function clearAuthTokens() {
  // 旧セッション向けに飛んでいる refresh 応答で状態を復活させないための世代カウンタ。
  sessionEpoch += 1
  return getAuthStorage().clearAuthTokens()
}

// AI 呼び出し前の残高不足（402 insufficient_credits）なら購入ダイアログを開く。
function openCreditDialogIfInsufficient(status, data) {
  if (status !== 402) return false
  const payload = extractInsufficientCreditsPayload(data)
  if (!payload) return false
  openCreditPurchaseDialog(payload)
  return true
}

export async function apiFetch(path, init = {}) {
  const headers = new Headers(init.headers || {})
  const token = getAccessToken()

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    credentials: init.credentials || 'include',
    headers,
  })

  if (response.status === 402) {
    // SSE など axios を通らない呼び出しでも、402 は同じ購入導線に乗せる
    const data = await response
      .clone()
      .json()
      .catch(() => null)
    openCreditDialogIfInsufficient(response.status, data)
  }

  return response
}

function isTokenExpiringSoon(token, thresholdMinutes = 5) {
  try {
    const decoded = jwtDecode(token)
    const exp = decoded.exp || 0
    const expiryTime = exp * 1000
    const currentTime = Date.now()
    const timeUntilExpiry = expiryTime - currentTime
    const thresholdMs = thresholdMinutes * 60 * 1000

    return timeUntilExpiry < thresholdMs
  } catch {
    // 復号できないトークンは refresh が必要とみなす。内容は一切ログに出さない。
    return true
  }
}

// これらのエンドポイントの 401 は「いま送った資格情報への回答」であり、
// セッション切れではない。refresh-and-retry もリダイレクトもしない
// （ログイン失敗のエラー表示が画面リロードで消えるのを防ぐ）。
function isAuthRetryExempt(url = '') {
  return [
    '/auth/login',
    '/auth/mfa-login',
    '/auth/refresh',
    '/auth/logout',
    '/auth/google',
    '/auth/google/callback',
  ].some((path) => url.includes(path))
}

// refresh の失敗を「セッション無効」と「一時的失敗」に分類する。
// 401（または token invalid を示す 400）だけがセッションの終わりで、
// ネット断・5xx・429 はトークンを保持したまま再試行すべき失敗。
function isInvalidRefreshResponse(error) {
  const { status, data } = error.response || {}
  if (status === 401) return true
  if (status !== 400) return false

  const code = data?.code || data?.detail?.code
  const detail = typeof data?.detail === 'string' ? data.detail : data?.message || ''
  return (
    ['token_not_valid', 'invalid_token'].includes(code) ||
    /token.*(invalid|not valid|expired|blacklisted)|(invalid|expired).*token/i.test(detail)
  )
}

function hasWebLocks() {
  return typeof navigator !== 'undefined' && Boolean(navigator.locks?.request)
}

/**
 * refresh リクエストを 1 本投げる。
 * Web はボディ無し（httpOnly Cookie がブラウザから自動で付く）。
 * Capacitor は Cookie を持てないので、保存済みトークンを本文で送る。
 */
function postRefresh() {
  const capacitor = isCapacitorApp()
  const data = capacitor ? { refresh: getRefreshToken() } : undefined

  return axios.post(`${getApiBaseUrl()}/auth/refresh`, data, {
    withCredentials: true,
    headers: { 'X-Auth-Client': capacitor ? 'capacitor' : 'web' },
  })
}

// 進行中の refresh を共有するための single-flight プロミス。
// バックエンドは refresh のたびに旧トークンをローテーション（blacklist）するため、
// 複数経路（リクエスト interceptor / 401 リトライ / auth.js のタイマー）が同時に
// refresh を走らせると、片方が相手のトークンを失効させて不当なログアウトを招く。
let inFlightRefresh = null
// ログアウトのたびに進む世代番号。進行中の refresh 応答を無効化するために使う。
let sessionEpoch = 0

/**
 * refresh トークンで新しいトークンペアを取得する（single-flight）。
 * refresh Cookie は全タブ共有かつ 1 回使うたびにローテーションされるので、
 * Web Locks でタブ間も直列化する（各タブはその時点の Cookie を送る）。
 * セッション無効と判定した場合はローカルの状態だけ消す。リダイレクトは呼び出し側に委ねる。
 */
export function refreshTokensSingleFlight() {
  if (inFlightRefresh) {
    return inFlightRefresh
  }

  if (!getAuthStorage().canRefresh()) {
    return Promise.reject(new Error('No refresh token available'))
  }

  const refresh = async () => {
    const epoch = sessionEpoch
    let response
    try {
      try {
        response = await postRefresh()
      } catch (error) {
        // Web Locks が無い環境では、リクエスト中に別タブが Cookie を
        // ローテーションしていることがある。1 回だけ再試行すれば新しい Cookie が付く。
        if (hasWebLocks() || !isInvalidRefreshResponse(error)) throw error
        response = await postRefresh()
      }
    } catch (error) {
      if (isInvalidRefreshResponse(error)) {
        // ローカルの状態だけ消す。ここで serverLogout() を呼ぶと、別タブが
        // ローテーションしたばかりの新しいトークンまで blacklist してしまう。
        await authService.clearLocalSession()
        error.sessionInvalid = true
      } else {
        // ネット断・5xx・429。トークンは保持したまま後で再試行する。
        authService.scheduleTokenRefresh()
      }
      throw error
    }

    // 進行中にログアウトされていたら、セッションを復活させない。
    if (epoch !== sessionEpoch) throw new Error('Session ended during refresh')
    await setAuthTokens(response.data.access, response.data.refresh)
    return response.data
  }

  inFlightRefresh = Promise.resolve()
    .then(() =>
      hasWebLocks() ? navigator.locks.request('tech-drill-token-refresh', refresh) : refresh()
    )
    .finally(() => {
      inFlightRefresh = null
    })

  return inFlightRefresh
}

/**
 * ログアウト時にサーバー側で refresh トークンを失効させる（ベストエフォート）。
 * 失敗してもローカルのログアウトは止めない。
 * **refresh の失敗からは呼ばない**（他タブの新しいトークンを巻き込むため）。
 */
export async function serverLogout() {
  const capacitor = isCapacitorApp()
  const refreshToken = getRefreshToken()
  if (capacitor && !refreshToken) {
    return
  }
  const data = capacitor ? { refresh: refreshToken } : undefined

  try {
    await axios.post(`${getApiBaseUrl()}/auth/logout`, data, {
      withCredentials: true,
      headers: { 'X-Auth-Client': capacitor ? 'capacitor' : 'web' },
    })
  } catch (error) {
    console.error('Server logout failed:', error.response?.status || 'network error')
  }
}

function redirectToLogin() {
  // /login をリロードすると、表示中のエラーメッセージが消えてしまう。
  if (window.location.pathname !== '/login') {
    window.location.href = '/login'
  }
}

async function refreshAccessToken(redirect = true) {
  try {
    const data = await refreshTokensSingleFlight()
    return data.access
  } catch (error) {
    if (isAccountDeletedError(error)) {
      await redirectAfterAccountDeleted(() => clearAuthTokens())
    } else if (error.sessionInvalid && redirect) {
      redirectToLogin()
    }
    throw error
  }
}

api.interceptors.request.use(
  async (config) => {
    let token = getAccessToken()

    if (token && !config._retry && !isAuthRetryExempt(config.url) && isTokenExpiringSoon(token)) {
      try {
        token = await refreshAccessToken(!config._skipAuthRedirect)
      } catch (error) {
        // 一時的な失敗で、まだ使える access トークンがあるならリクエストは通す。
        if (error.sessionInvalid || isTokenExpiringSoon(token, 0)) throw error
      }
    }

    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }

    return config
  },
  (error) => Promise.reject(error)
)

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config

    if (error.response?.status === 502) {
      error.response.data = {
        detail: 'サーバーに接続できません。しばらくお待ちください。',
        message: 'サーバーに接続できません。しばらくお待ちください。',
      }
      return Promise.reject(error)
    }

    if (error.response?.status === 503) {
      error.response.data = {
        detail: 'サービスが一時的に利用できません。しばらくお待ちください。',
        message: 'サービスが一時的に利用できません。しばらくお待ちください。',
      }
      return Promise.reject(error)
    }

    if (openCreditDialogIfInsufficient(error.response?.status, error.response?.data)) {
      return Promise.reject(error)
    }

    if (error.response?.status === 401 && isAccountDeletedError(error)) {
      await redirectAfterAccountDeleted(() => clearAuthTokens(), error)
      return Promise.reject(error)
    }

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !error.sessionInvalid &&
      !isAuthRetryExempt(originalRequest.url)
    ) {
      originalRequest._retry = true

      try {
        const newToken = await refreshAccessToken(!originalRequest._skipAuthRedirect)
        originalRequest.headers.Authorization = `Bearer ${newToken}`
        return api(originalRequest)
      } catch (refreshError) {
        // セッションが死んでいるときは元の 401 を返し、API のメッセージを画面に出す。
        // 一時的な refresh 失敗のときだけ refresh 側のエラーを返し、
        // 呼び出し側がローカル状態を保てるようにする。
        if (!refreshError.sessionInvalid) return Promise.reject(refreshError)
        error.sessionInvalid = true
      }
    }

    return Promise.reject(error)
  }
)

export default api
