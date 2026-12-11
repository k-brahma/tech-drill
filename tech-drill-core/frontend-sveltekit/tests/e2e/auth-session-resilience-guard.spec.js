import { expect, test } from '@playwright/test'

function json(route, body, status = 200) {
  return route.fulfill({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
}

/**
 * ログアウトは「明示的なログアウトボタン」からしか呼ばれてはいけないので、
 * /auth/logout の呼び出し回数を数えられるようにしておく。
 */
async function mockAuthEndpoints(page, { refresh }) {
  const logoutCalls = { count: 0 }

  await page.route('**/api/auth/refresh**', refresh)
  await page.route('**/api/auth/logout**', (route) => {
    logoutCalls.count += 1
    return json(route, { message: 'Logged out' })
  })
  await page.route('**/api/auth/me**', (route) => json(route, { detail: 'Unauthorized' }, 401))

  return logoutCalls
}

test.describe('Auth session resilience', () => {
  test('keeps the session when refresh fails transiently', async ({ page }) => {
    await mockAuthEndpoints(page, {
      refresh: (route) => json(route, { detail: 'Bad gateway' }, 503),
    })

    // /login は公開パスなので、route guard によるリダイレクトが結果を汚さない。
    await page.goto('/login')

    const result = await page.evaluate(async () => {
      const { authService, isAuthenticated } = await import('/src/lib/auth.js')

      isAuthenticated.set(true)
      let sessionInvalid = null
      try {
        await authService.refreshToken()
      } catch (error) {
        sessionInvalid = Boolean(error?.sessionInvalid)
      }

      let authenticated = false
      isAuthenticated.subscribe((value) => (authenticated = value))()
      return { authenticated, sessionInvalid, path: window.location.pathname }
    })

    // 一時的な失敗はセッションの終わりではない。状態もURLもそのまま。
    expect(result.sessionInvalid).toBe(false)
    expect(result.authenticated).toBe(true)
    expect(result.path).toBe('/login')
  })

  test('clears the session locally without calling the logout endpoint when refresh is rejected', async ({
    page,
  }) => {
    const logoutCalls = await mockAuthEndpoints(page, {
      refresh: (route) => json(route, { detail: 'Invalid refresh token' }, 401),
    })

    await page.goto('/login')

    const result = await page.evaluate(async () => {
      const { authService, isAuthenticated } = await import('/src/lib/auth.js')
      const { getAccessToken } = await import('/src/lib/api.js')

      isAuthenticated.set(true)
      let sessionInvalid = null
      try {
        await authService.refreshToken({ redirectOnFailure: false })
      } catch (error) {
        sessionInvalid = Boolean(error?.sessionInvalid)
      }

      let authenticated = true
      isAuthenticated.subscribe((value) => (authenticated = value))()
      return { authenticated, sessionInvalid, accessToken: getAccessToken() }
    })

    expect(result.sessionInvalid).toBe(true)
    expect(result.authenticated).toBe(false)
    expect(result.accessToken).toBe('')
    // サーバーへの logout は、他タブがローテーション済みのトークンまで
    // blacklist してしまうので呼んではいけない。
    expect(logoutCalls.count).toBe(0)
  })

  test('does not reload /login when a rejected refresh asks for a redirect', async ({ page }) => {
    await mockAuthEndpoints(page, {
      refresh: (route) => json(route, { detail: 'Invalid refresh token' }, 401),
    })

    await page.goto('/login')

    const result = await page.evaluate(async () => {
      // リロードされるとこのマーカーは消える。
      window.__NOT_RELOADED__ = true
      const { authService } = await import('/src/lib/auth.js')
      await authService.refreshToken({ redirectOnFailure: true }).catch(() => {})
      return { path: window.location.pathname, stillLoaded: window.__NOT_RELOADED__ === true }
    })

    // /login をリロードすると、表示中のログインエラーが消えてしまう。
    expect(result.path).toBe('/login')
    expect(result.stillLoaded).toBe(true)
  })
})
