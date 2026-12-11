import { test, expect } from '@playwright/test'
import { setupAuth } from './helpers/auth.js'

test.describe('Account Locale Refactor Guard', () => {
  test('updates UI language from account settings', async ({ page, context }) => {
    let currentUser = {
      id: 1,
      email: 'test@example.com',
      full_name: 'Test User',
      email_verified: true,
      date_joined: new Date().toISOString(),
      timezone: 'Asia/Tokyo',
      locale: 'ja',
    }

    await setupAuth(page, context, { user: currentUser })

    await page.route('**/api/auth/me**', (route) => {
      if (route.request().method() !== 'PATCH') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(currentUser),
        })
        return
      }

      const payload = JSON.parse(route.request().postData() || '{}')
      currentUser = { ...currentUser, ...payload }

      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(currentUser),
      })
    })

    await page.goto('/settings/account')
    await page.waitForLoadState('networkidle')

    await expect(page.getByRole('heading', { name: 'アカウント', exact: true })).toBeVisible()
    await page.getByRole('button', { name: '編集' }).click()
    await page.locator('#locale').selectOption('en')
    await page.getByRole('button', { name: '保存' }).click()

    await expect(page.getByRole('heading', { name: 'Account', exact: true })).toBeVisible()
    await expect(page.getByText('Profile updated', { exact: true })).toBeVisible()
    await expect(page.getByText('UI Language:', { exact: true })).toBeVisible()
    await expect(page.getByText('English', { exact: true })).toBeVisible()
    await expect(page.getByRole('link', { name: 'Drill', exact: true })).toBeVisible()
  })
})
