import { test, expect } from '@playwright/test'
import { createMockJwt, setAuthTokens } from './helpers/auth.js'

test.describe('Account deletion login notice', () => {
  test('does not show account deletion notice from a query parameter alone', async ({ page }) => {
    await page.goto('/login?account_deleted=1')

    await expect(
      page.getByText(/アカウントは削除されました。|Your account has been deleted\./)
    ).toBeHidden()
  })

  test('shows and consumes server-driven account deletion notice on login', async ({ page }) => {
    await page.goto('/login')
    await page.evaluate(() => {
      window.sessionStorage.setItem('tech-drill.auth-notice.account-deleted', '1')
    })

    await page.reload()

    await expect(
      page.getByText(/アカウントは削除されました。|Your account has been deleted\./)
    ).toBeVisible({ timeout: 10000 })

    await page.reload()

    await expect(
      page.getByText(/アカウントは削除されました。|Your account has been deleted\./)
    ).toBeHidden()
  })

  test('clears tokens and shows notice when refresh reports a deleted account', async ({
    page,
  }) => {
    await setAuthTokens(page, {
      accessToken: createMockJwt({ exp: Math.floor(Date.now() / 1000) + 1 }),
      refreshToken: 'deleted-account-refresh-token',
    })

    await page.route('**/api/auth/refresh', async (route) => {
      await route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'account_deleted' }),
      })
    })

    await page.route('**/api/auth/me**', async (route) => {
      await route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'account_deleted' }),
      })
    })

    await page.goto('/settings/account')
    await page.waitForURL('**/login')

    await expect(
      page.getByText(/アカウントは削除されました。|Your account has been deleted\./)
    ).toBeVisible()
    await expect
      .poll(async () => {
        const cookies = await page.context().cookies('http://localhost:5173')
        return cookies
          .filter(({ name }) => name === 'access_token' || name === 'refresh_token')
          .map(({ name }) => name)
          .sort()
      })
      .toEqual([])
  })
})
