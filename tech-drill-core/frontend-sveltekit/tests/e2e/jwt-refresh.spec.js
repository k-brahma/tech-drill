import { expect, test } from '@playwright/test'
import { createMockJwt, setAuthTokens } from './helpers/auth.js'

function json(route, body, status = 200, headers = {}) {
  return route.fulfill({
    status,
    headers,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
}

function mockUser() {
  return {
    id: 1,
    email: 'test@example.com',
    full_name: 'Test User',
    email_verified: true,
    date_joined: new Date().toISOString(),
    locale: 'ja',
  }
}

async function mockCurrentApp(page) {
  await page.route('**/api/auth/me**', (route) => json(route, mockUser()))
  await page.route('**/api/drill/tags/**', (route) => json(route, []))
}

test.describe('JWT Token Refresh', () => {
  test('schedules refresh for a valid token', async ({ page }) => {
    await setAuthTokens(page, {
      accessToken: createMockJwt({ exp: Math.floor(Date.now() / 1000) + 60 * 60 }),
    })
    await mockCurrentApp(page)

    let refreshScheduled = false
    page.on('console', (message) => {
      if (message.text().includes('Scheduling token refresh')) refreshScheduled = true
    })

    await page.goto('/drill')
    await expect(page.getByRole('heading', { name: 'ドリルをはじめる' })).toBeVisible()
    await expect.poll(() => refreshScheduled).toBe(true)
  })

  test('refreshes before sending a request when the token is near expiry', async ({ page }) => {
    await setAuthTokens(page, {
      accessToken: createMockJwt({ exp: Math.floor(Date.now() / 1000) + 4 * 60 }),
      refreshToken: 'mock-refresh-token',
    })
    await mockCurrentApp(page)

    let refreshCalls = 0
    await page.route('**/api/auth/refresh**', (route) => {
      refreshCalls += 1
      return json(
        route,
        {
          access: createMockJwt({ exp: Math.floor(Date.now() / 1000) + 60 * 60 }),
          refresh: 'new-refresh-token',
          user: mockUser(),
        },
        200,
        { 'Set-Cookie': 'refresh_token=new-refresh-token; Path=/; HttpOnly; SameSite=Strict' }
      )
    })

    await page.goto('/drill')
    await expect(page.getByRole('heading', { name: 'ドリルをはじめる' })).toBeVisible()
    await expect.poll(() => refreshCalls).toBe(1)
  })

  test('retries a rejected drill request after refreshing', async ({ page }) => {
    await setAuthTokens(page, {
      accessToken: createMockJwt({ exp: Math.floor(Date.now() / 1000) + 60 * 60 }),
      refreshToken: 'mock-refresh-token',
    })
    await page.route('**/api/auth/me**', (route) => json(route, mockUser()))

    let tagsCalls = 0
    await page.route('**/api/drill/tags/**', (route) => {
      tagsCalls += 1
      return tagsCalls === 1 ? json(route, { detail: 'Token expired' }, 401) : json(route, [])
    })

    let refreshCalls = 0
    await page.route('**/api/auth/refresh**', (route) => {
      refreshCalls += 1
      return json(route, {
        access: createMockJwt({ exp: Math.floor(Date.now() / 1000) + 60 * 60 }),
        refresh: 'new-refresh-token',
        user: mockUser(),
      })
    })

    await page.goto('/drill')
    await expect(page.getByRole('heading', { name: 'ドリルをはじめる' })).toBeVisible()
    await expect.poll(() => refreshCalls).toBe(1)
    await expect.poll(() => tagsCalls).toBe(2)
  })

  test('redirects to login when token refresh fails', async ({ page }) => {
    await setAuthTokens(page, {
      accessToken: createMockJwt({ exp: Math.floor(Date.now() / 1000) + 60 * 60 }),
      refreshToken: 'invalid-refresh-token',
    })

    await page.route('**/api/auth/me**', (route) => json(route, { detail: 'Token expired' }, 401))
    await page.route('**/api/auth/refresh**', (route) =>
      json(route, { detail: 'Invalid refresh token' }, 401)
    )

    await page.goto('/drill')
    await page.waitForURL(/\/login$/, { timeout: 10000 })
    await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible()
  })
})
