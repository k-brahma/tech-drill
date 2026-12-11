import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi, setupUnauthenticatedRoutes } from './helpers/auth.js'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function setupNavigationApi(page, context) {
  await setupAuthenticatedApi(page, context, async (route) => {
    const path = new URL(route.request().url()).pathname

    if (path === '/api/drill/tags/') return json(route, [])
    if (path === '/api/drill/summary/') {
      return json(route, {
        total_questions: 0,
        answered_questions: 0,
        total_answers: 0,
        weak_questions: 0,
        tags: [],
      })
    }
    if (path === '/api/drill/answers/') return json(route, [])
    if (path === '/api/drill/encounters/') return json(route, [])

    return json(route, {}, 404)
  })
}

test.describe('Navigation', () => {
  test('navigates between drill and history', async ({ page, context }) => {
    await setupNavigationApi(page, context)
    await page.goto('/drill')

    await expect(page.getByRole('link', { name: 'ドリル', exact: true })).toBeVisible()
    await page.getByRole('link', { name: '履歴', exact: true }).click()
    await expect(page).toHaveURL(/\/history$/)
    await expect(page.getByRole('heading', { name: '学習履歴' })).toBeVisible()

    await page.getByRole('link', { name: 'ドリル', exact: true }).click()
    await expect(page).toHaveURL(/\/drill$/)
    await expect(page.getByRole('heading', { name: 'ドリルをはじめる' })).toBeVisible()
  })

  test('shows the current navigation and logout action', async ({ page, context }) => {
    await setupNavigationApi(page, context)
    await page.goto('/drill')

    await expect(page.locator('h1.brand-title')).toContainText('TechDrill')
    const desktopLinks = page.locator('.nav-links').getByRole('link')
    await expect(desktopLinks).toHaveText(['ドリル', '問題一覧', '履歴', 'ライブラリ'])
    await expect(desktopLinks.nth(1)).toHaveAttribute('href', '/questions')

    await page.locator('.user-menu-button').click()
    await expect(page.getByRole('button', { name: 'ログアウト' })).toBeVisible()
  })

  test('uses the mobile menu below the 960px breakpoint', async ({ page, context }) => {
    await page.setViewportSize({ width: 959, height: 800 })
    await setupNavigationApi(page, context)
    await page.goto('/drill')

    await expect(page.getByRole('button', { name: 'メニューを開く' })).toBeVisible()
    await expect(page.locator('.nav-links')).toBeHidden()
    await page.getByRole('button', { name: 'メニューを開く' }).click()
    await expect(page.locator('.mobile-menu-panel')).toBeVisible()
    await expect(
      page.locator('.mobile-menu-panel').getByRole('link', { name: '問題一覧' })
    ).toBeVisible()
    await expect(
      page.locator('.mobile-menu-panel').getByRole('link', { name: '履歴' })
    ).toBeVisible()
    await expect(
      page.locator('.mobile-menu-panel').getByRole('link', { name: 'ライブラリ' })
    ).toBeVisible()

    const dimensions = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }))
    expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.clientWidth)
  })

  test('redirects a protected route to login when not authenticated', async ({ page }) => {
    await setupUnauthenticatedRoutes(page)
    await page.goto('/drill')
    await page.waitForURL(/\/login$/, { timeout: 10000 })
    await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible()
  })

  test('logs out and returns to login', async ({ page, context }) => {
    await setupNavigationApi(page, context)
    await page.goto('/drill')
    await page.locator('.user-menu-button').click()
    await page.getByRole('button', { name: 'ログアウト' }).click()

    await page.waitForURL(/\/login$/, { timeout: 10000 })
    await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible()
  })
})
