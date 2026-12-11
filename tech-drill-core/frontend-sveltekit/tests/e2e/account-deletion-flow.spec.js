import { test, expect } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const TOKEN = 'e2e-delete-token'
const SUBSCRIPTION_MESSAGE =
  'サブスクリプションが継続中です。課金画面の「サブスクリプションの管理」から解約してから、アカウントを削除してください。'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

function pathOf(route) {
  return new URL(route.request().url()).pathname.replace(/\/$/, '')
}

test.describe('Account deletion flow (immediate)', () => {
  test('settings sends the confirmation email and explains that deletion is immediate', async ({
    page,
    context,
  }) => {
    let requestedEmail = null
    await setupAuthenticatedApi(page, context, async (route) => {
      const path = pathOf(route)
      if (path === '/api/auth/mfa/status') return json(route, { is_enabled: false })
      if (path === '/api/auth/me/delete-request') {
        requestedEmail = route.request().postDataJSON().confirmation_email
        return json(route, { message: 'Account deletion confirmation email sent' })
      }
      return json(route, {}, 404)
    })

    await page.goto('/settings/account')

    await expect(page.getByRole('heading', { name: 'アカウント削除' })).toBeVisible()
    await expect(page.getByText(/すぐに完全に削除され/)).toBeVisible()
    await expect(page.getByText(/猶予|予約/)).toHaveCount(0)

    await page.getByLabel('確認のためメールアドレスを入力').fill('test@example.com')
    await page.getByRole('button', { name: '確認メールを送信' }).click()

    await expect(page.getByText(/アカウント削除の確認メールを送信しました/)).toBeVisible()
    expect(requestedEmail).toBe('test@example.com')
  })

  test('settings shows the renewing-subscription refusal from the server', async ({
    page,
    context,
  }) => {
    await setupAuthenticatedApi(page, context, async (route) => {
      const path = pathOf(route)
      if (path === '/api/auth/mfa/status') return json(route, { is_enabled: false })
      if (path === '/api/auth/me/delete-request') {
        return json(route, { detail: SUBSCRIPTION_MESSAGE }, 400)
      }
      return json(route, {}, 404)
    })

    await page.goto('/settings/account')
    await page.getByLabel('確認のためメールアドレスを入力').fill('test@example.com')
    await page.getByRole('button', { name: '確認メールを送信' }).click()

    await expect(page.getByText(SUBSCRIPTION_MESSAGE)).toBeVisible()
    await expect(page.getByText(/アカウント削除の確認メールを送信しました/)).toHaveCount(0)
  })

  test('confirming deletes the account and lands on login with the deleted notice', async ({
    page,
    context,
  }) => {
    let confirmedToken = null
    await setupAuthenticatedApi(page, context, async (route) => {
      const path = pathOf(route)
      if (path === '/api/auth/me/delete-confirm/validate') return json(route, { valid: true })
      if (path === '/api/auth/me/delete-confirm') {
        confirmedToken = route.request().postDataJSON().token
        return json(route, { message: 'Account deleted' })
      }
      return json(route, {}, 404)
    })

    await page.goto(`/account/delete/confirm/${TOKEN}`)

    await expect(
      page.getByRole('heading', { name: 'アカウント削除の最終確認', level: 1 })
    ).toBeVisible()
    await expect(page.getByText(/猶予|予約/)).toHaveCount(0)

    const deleteButton = page.getByRole('button', { name: 'アカウントを削除' })
    await expect(deleteButton).toBeDisabled()
    await page.getByRole('checkbox').check()
    await deleteButton.click()

    await page.waitForURL('**/login')
    await expect(page.getByText('アカウントは削除されました。')).toBeVisible()
    expect(confirmedToken).toBe(TOKEN)
  })

  test('a renewing subscription keeps the user on the confirm page with the reason', async ({
    page,
    context,
  }) => {
    await setupAuthenticatedApi(page, context, async (route) => {
      const path = pathOf(route)
      if (path === '/api/auth/me/delete-confirm/validate') return json(route, { valid: true })
      if (path === '/api/auth/me/delete-confirm') {
        return json(route, { detail: SUBSCRIPTION_MESSAGE }, 400)
      }
      return json(route, {}, 404)
    })

    await page.goto(`/account/delete/confirm/${TOKEN}`)
    await page.getByRole('checkbox').check()
    await page.getByRole('button', { name: 'アカウントを削除' }).click()

    await expect(page.getByText(SUBSCRIPTION_MESSAGE)).toBeVisible()
    // リンク自体はまだ有効なので「無効なリンク」扱いにはしない
    await expect(
      page.getByRole('heading', { name: 'アカウント削除の最終確認', level: 1 })
    ).toBeVisible()
    await expect(page).toHaveURL(new RegExp(`/account/delete/confirm/${TOKEN}$`))
  })

  test('an expired or used link is reported as invalid', async ({ page, context }) => {
    await setupAuthenticatedApi(page, context, async (route) => {
      const path = pathOf(route)
      if (path === '/api/auth/me/delete-confirm/validate') {
        return json(route, { detail: 'Invalid or expired token' }, 404)
      }
      return json(route, {}, 404)
    })

    await page.goto(`/account/delete/confirm/${TOKEN}`)

    await expect(
      page.getByRole('heading', { name: '削除確認リンクが無効です', level: 1 })
    ).toBeVisible()
    await expect(page.getByRole('button', { name: 'アカウントを削除' })).toHaveCount(0)
  })
})
