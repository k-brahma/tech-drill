import { test, expect } from '@playwright/test'
import {
  mockAuthentication,
  mockCodes,
  mockBackupCodes,
  mockQrCodeUrl,
  mockSecretKey,
  testUsers,
} from './helpers/mfa-utils.js'

const testUser = testUsers.mfaEnabled

function createMockJwt(expiryMinutes = 60) {
  const now = Math.floor(Date.now() / 1000)
  const exp = now + expiryMinutes * 60
  const payload = {
    exp,
    iat: now,
    user_id: 1,
    email: testUser.email,
  }

  const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
  const payloadEncoded = btoa(JSON.stringify(payload))
  return `${header}.${payloadEncoded}.mock_signature`
}

async function mockLoggedInAccount(page, { enabled = false, backupCodesRemaining = 0 } = {}) {
  await mockAuthentication(page, testUser)

  await page.route('**/api/auth/mfa/status', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        enabled,
        backup_codes_remaining: backupCodesRemaining,
      }),
    })
  })
}

async function openAccountPage(page) {
  await page.goto('/settings/account')
  await expect(page.getByRole('heading', { name: 'アカウント', exact: true })).toBeVisible({
    timeout: 10000,
  })
  await expect(
    page
      .locator('.security-card')
      .filter({ has: page.getByRole('heading', { name: '二段階認証 (2FA)' }) })
      .first()
  ).toBeVisible({ timeout: 10000 })
}

async function openSetupWizard(page) {
  await page.getByRole('button', { name: '二段階認証を設定' }).click()
  await expect(page.locator('.modal-overlay')).toBeVisible()
  await expect(page.getByRole('heading', { name: /ステップ 1\/3/ })).toBeVisible()
}

async function mockSetup(page, backupCodes = mockBackupCodes) {
  await page.route('**/api/auth/mfa/setup', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        qr_code: mockQrCodeUrl,
        secret: mockSecretKey,
        backup_codes: backupCodes,
      }),
    })
  })
}

async function mockLoginScreen(page) {
  await page.route('**/api/csrf/**', async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: '{}' })
  })

  await page.route('**/api/auth/me', async (route) => {
    await route.fulfill({
      status: 401,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'Not authenticated' }),
    })
  })

  await page.route('**/api/auth/refresh', async (route) => {
    await route.fulfill({
      status: 401,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'Refresh token is invalid' }),
    })
  })
}

test.describe('MFA (Multi-Factor Authentication)', () => {
  test.describe('MFA Setup Flow', () => {
    test.beforeEach(async ({ page }) => {
      await mockLoggedInAccount(page)
      await openAccountPage(page)
    })

    test('shows disabled state initially', async ({ page }) => {
      await expect(page.locator('.status-badge.disabled')).toContainText('無効')
      await expect(page.getByRole('button', { name: '二段階認証を設定' })).toBeVisible()
    })

    test('opens setup wizard', async ({ page }) => {
      await mockSetup(page)
      await openSetupWizard(page)
      await expect(page.locator('img[alt="QR Code"]')).toBeVisible()
    })

    test('completes setup successfully', async ({ page }) => {
      await mockSetup(page)
      await page.route('**/api/auth/mfa/verify', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ success: true, message: 'MFA has been enabled successfully' }),
        })
      })

      await openSetupWizard(page)
      await page.getByRole('button', { name: '次へ' }).click()
      await expect(page.getByRole('heading', { name: /ステップ 2\/3/ })).toBeVisible()
      await page.locator('input.code-input').fill(mockCodes.valid)
      await page.getByRole('button', { name: '確認して有効化' }).click()

      await expect(page.getByRole('heading', { name: /ステップ 3\/3/ })).toBeVisible()
      await expect(page.locator('.backup-code')).toHaveCount(8)
      await page.getByRole('button', { name: '完了', exact: true }).click()
      await expect(page.locator('.modal-overlay')).not.toBeVisible()
    })

    test('shows validation error for invalid TOTP code', async ({ page }) => {
      await mockSetup(page, [mockBackupCodes[0]])
      await page.route('**/api/auth/mfa/verify', async (route) => {
        await route.fulfill({
          status: 400,
          contentType: 'application/json',
          body: JSON.stringify({ error: 'Invalid code' }),
        })
      })

      await openSetupWizard(page)
      await page.getByRole('button', { name: '次へ' }).click()
      await page.locator('input.code-input').fill('000000')
      await page.getByRole('button', { name: '確認して有効化' }).click()

      await expect(page.locator('.error')).toContainText('コードが正しくありません')
    })

    test('shows manual secret key entry', async ({ page }) => {
      await mockSetup(page, [mockBackupCodes[0]])
      await openSetupWizard(page)
      await page.locator('summary').filter({ hasText: 'QRコードをスキャンできない場合' }).click()
      await expect(page.locator('.secret-key')).toContainText(mockSecretKey)
    })
  })

  test.describe('MFA Login Flow', () => {
    test.beforeEach(async ({ page }) => {
      await mockLoginScreen(page)
    })

    test('shows MFA input after password authentication', async ({ page }) => {
      await page.route('**/api/auth/login', async (route) => {
        await route.fulfill({
          status: 202,
          contentType: 'application/json',
          body: JSON.stringify({ requires_mfa: true, temp_token: 'temp-token-123' }),
        })
      })

      await page.goto('/login')
      await page.fill('input[name="email"]', testUser.email)
      await page.fill('input[name="password"]', testUser.password)
      await page.getByRole('button', { name: 'ログイン', exact: true }).click()

      await expect(page.getByRole('heading', { name: '二段階認証' })).toBeVisible()
      await expect(page.locator('input.code-input')).toBeVisible()
      await expect(page.getByRole('button', { name: '確認', exact: true })).toBeVisible()
      await expect(page.getByRole('button', { name: 'キャンセル', exact: true })).toBeVisible()
    })

    test('logs in successfully with valid MFA code', async ({ page }) => {
      let submittedMfaCode = ''

      await page.route('**/api/auth/login', async (route) => {
        await route.fulfill({
          status: 202,
          contentType: 'application/json',
          body: JSON.stringify({ requires_mfa: true, temp_token: 'temp-token-123' }),
        })
      })
      await page.route('**/api/auth/mfa-login', async (route) => {
        const body = await route.request().postDataJSON()
        submittedMfaCode = body.code
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            access: createMockJwt(),
            refresh: 'refresh-token-123',
            user: { id: 1, email: testUser.email, full_name: testUser.fullName, locale: 'ja' },
          }),
        })
      })
      await page.route('**/api/auth/me', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: 1,
            email: testUser.email,
            full_name: testUser.fullName,
            oauth_provider: null,
            locale: 'ja',
          }),
        })
      })

      await page.goto('/login')
      await page.fill('input[name="email"]', testUser.email)
      await page.fill('input[name="password"]', testUser.password)
      await page.getByRole('button', { name: 'ログイン', exact: true }).click()
      await page.locator('input.code-input').fill(mockCodes.valid)
      await page.getByRole('button', { name: '確認', exact: true }).click()

      await expect.poll(() => submittedMfaCode).toBe(mockCodes.valid)
      await expect
        .poll(async () =>
          page.evaluate(() => window.localStorage.getItem('tech-drill.auth.refresh-token'))
        )
        .toBeNull()
    })

    test('shows error for invalid MFA code during login', async ({ page }) => {
      await page.route('**/api/auth/login', async (route) => {
        await route.fulfill({
          status: 202,
          contentType: 'application/json',
          body: JSON.stringify({ requires_mfa: true, temp_token: 'temp-token-123' }),
        })
      })
      await page.route('**/api/auth/mfa-login', async (route) => {
        await route.fulfill({
          status: 401,
          contentType: 'application/json',
          body: JSON.stringify({ error: 'Invalid code. 2 attempts remaining' }),
        })
      })

      await page.goto('/login')
      await page.fill('input[name="email"]', testUser.email)
      await page.fill('input[name="password"]', testUser.password)
      await page.getByRole('button', { name: 'ログイン', exact: true }).click()
      await page.locator('input.code-input').fill('000000')
      await page.getByRole('button', { name: '確認', exact: true }).click()

      await expect(page.locator('.error-message')).toContainText('Invalid code')
    })

    test('allows canceling MFA and returns to login', async ({ page }) => {
      await page.route('**/api/auth/login', async (route) => {
        await route.fulfill({
          status: 202,
          contentType: 'application/json',
          body: JSON.stringify({ requires_mfa: true, temp_token: 'temp-token-123' }),
        })
      })

      await page.goto('/login')
      await page.fill('input[name="email"]', testUser.email)
      await page.fill('input[name="password"]', testUser.password)
      await page.getByRole('button', { name: 'ログイン', exact: true }).click()
      await page.getByRole('button', { name: 'キャンセル', exact: true }).click()

      await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible()
      await expect(page.locator('input[name="password"]')).toHaveValue('')
    })

    test('allows login with backup code', async ({ page }) => {
      await page.unroute('**/api/auth/me')
      await page.unroute('**/api/auth/refresh')
      let submittedBackupCode = ''

      await page.route('**/api/auth/login', async (route) => {
        await route.fulfill({
          status: 202,
          contentType: 'application/json',
          body: JSON.stringify({ requires_mfa: true, temp_token: 'temp-token-123' }),
        })
      })
      await page.route('**/api/auth/mfa-login', async (route) => {
        const body = await route.request().postDataJSON()
        submittedBackupCode = body.code
        await route.fulfill({
          status: body.code === mockBackupCodes[0] ? 200 : 401,
          contentType: 'application/json',
          body: JSON.stringify(
            body.code === mockBackupCodes[0]
              ? {
                  access: createMockJwt(),
                  refresh: 'refresh-token-123',
                  user: {
                    id: 1,
                    email: testUser.email,
                    full_name: testUser.fullName,
                    locale: 'ja',
                  },
                }
              : { error: 'Invalid backup code' }
          ),
        })
      })
      await page.route('**/api/auth/me', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: 1,
            email: testUser.email,
            full_name: testUser.fullName,
            oauth_provider: null,
            locale: 'ja',
          }),
        })
      })
      await page.route('**/api/auth/refresh', async (route) => {
        await route.fulfill({
          status: 401,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'Refresh token is invalid' }),
        })
      })

      await page.goto('/login')
      await page.fill('input[name="email"]', testUser.email)
      await page.fill('input[name="password"]', testUser.password)
      await page.getByRole('button', { name: 'ログイン', exact: true }).click()
      await page.getByRole('button', { name: 'バックアップコードを使用' }).click()
      await expect(page.locator('input.backup-code-input')).toBeVisible()
      await page.locator('input.backup-code-input').fill(mockBackupCodes[0])
      await page.getByRole('button', { name: '確認', exact: true }).click()

      await expect.poll(() => submittedBackupCode).toBe(mockBackupCodes[0])
      await expect
        .poll(async () =>
          page.evaluate(() => window.localStorage.getItem('tech-drill.auth.refresh-token'))
        )
        .toBeNull()
    })

    test('allows switching between TOTP and backup code modes', async ({ page }) => {
      await page.route('**/api/auth/login', async (route) => {
        await route.fulfill({
          status: 202,
          contentType: 'application/json',
          body: JSON.stringify({ requires_mfa: true, temp_token: 'temp-token-123' }),
        })
      })

      await page.goto('/login')
      await page.fill('input[name="email"]', testUser.email)
      await page.fill('input[name="password"]', testUser.password)
      await page.getByRole('button', { name: 'ログイン', exact: true }).click()

      await expect(page.locator('input.code-input')).toBeVisible()
      await page.getByRole('button', { name: 'バックアップコードを使用' }).click()
      await expect(page.locator('input.backup-code-input')).toBeVisible()
      await page.getByRole('button', { name: '認証アプリのコードを使用' }).click()
      await expect(page.locator('input.code-input')).toBeVisible()
    })
  })

  test.describe('MFA Disable Flow', () => {
    test.beforeEach(async ({ page }) => {
      await mockLoggedInAccount(page, { enabled: true, backupCodesRemaining: 6 })
      await openAccountPage(page)
    })

    test('shows MFA enabled status and disable option', async ({ page }) => {
      await expect(page.locator('.status-badge.enabled')).toContainText('有効')
      await expect(page.getByText('残りのバックアップコード: 6')).toBeVisible()
      await expect(page.getByRole('button', { name: '二段階認証を無効化' })).toBeVisible()
    })

    test('disables MFA with valid code', async ({ page }) => {
      await page.route('**/api/auth/mfa/disable', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ success: true, message: 'MFA has been disabled' }),
        })
      })

      await page.getByRole('button', { name: '二段階認証を無効化' }).click()
      await page.getByRole('button', { name: 'リスクを理解して続行' }).click()
      await page.locator('input.code-input').fill(mockCodes.valid)
      await page.getByRole('button', { name: '無効化を実行' }).click()
      await expect(page.locator('.modal-overlay')).not.toBeVisible()
    })

    test('shows error for invalid code during disable', async ({ page }) => {
      await page.route('**/api/auth/mfa/disable', async (route) => {
        await route.fulfill({
          status: 401,
          contentType: 'application/json',
          body: JSON.stringify({ error: 'Invalid code' }),
        })
      })

      await page.getByRole('button', { name: '二段階認証を無効化' }).click()
      await page.getByRole('button', { name: 'リスクを理解して続行' }).click()
      await page.locator('input.code-input').fill('000000')
      await page.getByRole('button', { name: '無効化を実行' }).click()
      await expect(page.locator('.error')).toContainText('コードが正しくありません')
    })
  })

  test.describe('Backup Code Management', () => {
    test.beforeEach(async ({ page }) => {
      await mockLoggedInAccount(page, { enabled: true, backupCodesRemaining: 3 })
      await openAccountPage(page)
    })

    test('shows regenerate backup codes button when MFA is enabled', async ({ page }) => {
      await expect(page.getByRole('button', { name: 'バックアップコードを再生成' })).toBeVisible()
      await expect(page.getByText('残りのバックアップコード: 3')).toBeVisible()
    })

    test('regenerates backup codes successfully', async ({ page }) => {
      await page.route('**/api/auth/mfa/regenerate-backup-codes', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            backup_codes: [
              '9999-1111',
              '9999-2222',
              '9999-3333',
              '9999-4444',
              '9999-5555',
              '9999-6666',
              '9999-7777',
              '9999-8888',
            ],
          }),
        })
      })

      await page.getByRole('button', { name: 'バックアップコードを再生成' }).click()
      await page.locator('input.code-input').fill(mockCodes.valid)
      await page.getByRole('button', { name: '再生成', exact: true }).click()
      await expect(page.getByRole('heading', { name: '新しいバックアップコード' })).toBeVisible()
      await expect(page.locator('.backup-code')).toHaveCount(8)
      await expect(page.locator('.backup-code').first()).toContainText('9999-1111')
    })

    test('shows error for invalid code during regeneration', async ({ page }) => {
      await page.route('**/api/auth/mfa/regenerate-backup-codes', async (route) => {
        await route.fulfill({
          status: 401,
          contentType: 'application/json',
          body: JSON.stringify({ error: 'コードが正しくありません。' }),
        })
      })

      await page.getByRole('button', { name: 'バックアップコードを再生成' }).click()
      await page.locator('input.code-input').fill('000000')
      await page.getByRole('button', { name: '再生成', exact: true }).click()
      await expect(page.locator('.error')).toContainText('コードが正しくありません')
    })
  })

  test.describe('Navigation and User Menu', () => {
    test('shows account settings link in user menu', async ({ page }) => {
      await mockAuthentication(page, testUser)
      await page.goto('/drill')
      await page.waitForLoadState('networkidle')
      await page.locator('.user-menu-button').first().click()
      await expect(page.locator('.user-dropdown')).toBeVisible()
      await expect(page.locator('a[href="/settings/account"]').first()).toBeVisible()
    })

    test('navigates to account settings from user menu', async ({ page }) => {
      await mockAuthentication(page, testUser)
      await page.goto('/drill')
      await page.waitForLoadState('networkidle')
      await page.locator('.user-menu-button').first().click()
      await page.locator('a[href="/settings/account"]').first().click()
      await page.waitForURL('**/settings/account')
      await expect(page.getByRole('heading', { name: 'アカウント' })).toBeVisible()
    })
  })

  test.describe('Component Behavior', () => {
    test('MFA code input only accepts 6 digits', async ({ page }) => {
      await mockLoggedInAccount(page)
      await mockSetup(page, [mockBackupCodes[0]])
      await openAccountPage(page)
      await openSetupWizard(page)
      await page.getByRole('button', { name: '次へ' }).click()

      const codeInput = page.locator('input.code-input')
      await codeInput.fill('123456789')
      await expect(codeInput).toHaveValue('123456')
    })

    test('backup codes are downloadable and copyable', async ({ page }) => {
      await mockLoggedInAccount(page)
      await mockSetup(page)
      await page.route('**/api/auth/mfa/verify', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ success: true }),
        })
      })

      await openAccountPage(page)
      await openSetupWizard(page)
      await page.getByRole('button', { name: '次へ' }).click()
      await page.locator('input.code-input').fill(mockCodes.valid)
      await page.getByRole('button', { name: '確認して有効化' }).click()

      await expect(page.locator('.backup-code')).toHaveCount(8)
      await expect(page.getByRole('button', { name: 'ダウンロード' })).toBeVisible()
      await expect(page.getByRole('button', { name: 'コピー' })).toBeVisible()
    })
  })
})
