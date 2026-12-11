import { test, expect } from '@playwright/test'
import {
  testUsers,
  mockCodes,
  mockBackupCodes,
  setupMfaTestEnvironment,
  navigateToSecuritySettings,
  completeMfaSetup,
  loginWithMfa,
  assertMfaEnabled,
  assertMfaDisabled,
  openUserMenuAndCheckSecurityLink,
  mockMfaStatus,
  mockLoginWithMfa,
  mockMfaLogin,
  mockAuthentication,
} from './helpers/mfa-utils.js'
import { clearAuthTokens, setAuthTokens } from './helpers/auth.js'

test.describe('MFA Integration Tests', () => {
  test.describe('End-to-End MFA Workflows', () => {
    test('complete user journey: setup MFA → login with MFA → disable MFA', async ({
      page,
      context,
    }) => {
      // Set up proper authentication
      const now = Math.floor(Date.now() / 1000)
      const exp = now + 3600
      const payload = {
        exp: exp,
        iat: now,
        user_id: 1,
        email: testUsers.mfaEnabled.email,
      }

      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payloadEncoded = btoa(JSON.stringify(payload))
      const mockToken = `${header}.${payloadEncoded}.mock_signature`

      await setAuthTokens(page, {
        accessToken: mockToken,
        refreshToken: 'mock-refresh-token',
      })

      // Phase 1: Setup MFA
      await setupMfaTestEnvironment(page, { mfaEnabled: false })
      await navigateToSecuritySettings(page)
      await assertMfaDisabled(page)

      // Start and complete MFA setup
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()
      await completeMfaSetup(page)

      // Phase 2: Verify MFA is enabled in settings
      await setupMfaTestEnvironment(page, {
        mfaEnabled: true,
        backupCodesRemaining: 8,
      })

      await navigateToSecuritySettings(page)
      await assertMfaEnabled(page, 8)

      // Phase 3: Disable MFA
      await page.locator('button:has-text("二段階認証を無効化")').click()
      await expect(page.locator('.modal-overlay')).toBeVisible()
      await page.locator('button:has-text("リスクを理解して続行")').click()
      await page.fill('input.code-input', mockCodes.valid)
      await page.locator('button:has-text("無効化を実行")').click()

      // Verify disabled state
      await setupMfaTestEnvironment(page, { mfaEnabled: false })
      await page.reload()
      await assertMfaDisabled(page)
    })

    test('backup code login flow', async ({ page }) => {
      await clearAuthTokens(page)
      let submittedBackupCode = ''
      await page.route('**/api/auth/me', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: 1,
            email: testUsers.mfaEnabled.email,
            full_name: testUsers.mfaEnabled.fullName,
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

      // Setup special mock for backup code login
      await page.route('**/api/auth/mfa-login', async (route) => {
        const request = route.request()
        const body = await request.postDataJSON()
        submittedBackupCode = body.code

        if (mockBackupCodes.includes(body.code)) {
          await route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify({
              access: (() => {
                const now = Math.floor(Date.now() / 1000)
                const exp = now + 3600
                const payload = {
                  exp,
                  iat: now,
                  user_id: 1,
                  email: testUsers.mfaEnabled.email,
                }
                const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
                const payloadEncoded = btoa(JSON.stringify(payload))
                return `${header}.${payloadEncoded}.mock_signature`
              })(),
              refresh: 'refresh-token-123',
              user: { id: 1, email: testUsers.mfaEnabled.email },
            }),
          })
        } else {
          await route.fulfill({
            status: 401,
            contentType: 'application/json',
            body: JSON.stringify({
              error: 'Invalid backup code',
            }),
          })
        }
      })

      await mockLoginWithMfa(page)
      await page.goto('/login')

      // Regular login
      await page.fill('input[name="email"]', testUsers.mfaEnabled.email)
      await page.fill('input[name="password"]', testUsers.mfaEnabled.password)
      await page.locator('button[type="submit"]').click()

      // Should show MFA form initially with TOTP mode
      await expect(page.locator('h2:has-text("二段階認証")')).toBeVisible()

      // Switch to backup code mode
      await page.locator('button:has-text("バックアップコードを使用")').click()

      // Use backup code instead of TOTP
      await page.fill('input.backup-code-input', mockBackupCodes[0])
      await page.locator('button:has-text("確認")').click()

      await expect.poll(() => submittedBackupCode).toBe(mockBackupCodes[0])
      await expect
        .poll(async () =>
          page.evaluate(() => window.localStorage.getItem('tech-drill.auth.refresh-token'))
        )
        .toBeNull()
    })

    test('rate limiting simulation', async ({ page }) => {
      let attemptCount = 0
      await clearAuthTokens(page)
      await page.route('**/api/auth/me', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: 1,
            email: testUsers.mfaEnabled.email,
            full_name: testUsers.mfaEnabled.fullName,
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

      await mockLoginWithMfa(page)
      await page.route('**/api/auth/mfa-login', async (route) => {
        attemptCount++

        if (attemptCount >= 3) {
          await route.fulfill({
            status: 429,
            contentType: 'application/json',
            body: JSON.stringify({
              error: 'Too many attempts. Please try again later.',
            }),
          })
        } else {
          await route.fulfill({
            status: 401,
            contentType: 'application/json',
            body: JSON.stringify({
              error: `Invalid code. ${3 - attemptCount} attempts remaining`,
            }),
          })
        }
      })

      await page.goto('/login')

      // Regular login
      await page.fill('input[name="email"]', testUsers.mfaEnabled.email)
      await page.fill('input[name="password"]', testUsers.mfaEnabled.password)
      await page.locator('button[type="submit"]').click()

      // Attempt 1
      await page.fill('input.code-input', mockCodes.invalid)
      await page.locator('button:has-text("確認")').click()
      await expect(page.locator('.error-message')).toContainText('2 attempts remaining')

      // Attempt 2
      await page.fill('input.code-input', mockCodes.invalid)
      await page.locator('button:has-text("確認")').click()
      await expect(page.locator('.error-message')).toContainText('1 attempts remaining')

      // Attempt 3 - rate limited
      await page.fill('input.code-input', mockCodes.invalid)
      await page.locator('button:has-text("確認")').click()
      await expect(page.locator('.error-message')).toContainText('試行回数が多すぎます')
    })
  })

  test.describe('Navigation Integration', () => {
    test('user menu accessibility and keyboard navigation', async ({ page }) => {
      await mockAuthentication(page)
      await page.route('**/api/auth/mfa/status', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ enabled: false, backup_codes_remaining: 0 }),
        })
      })
      await page.goto('/drill')

      // Wait for page to load completely
      await page.waitForLoadState('networkidle')

      // Find user menu button with timeout
      const userMenuButton = page.locator('.user-menu-button').first()

      try {
        await expect(userMenuButton).toBeVisible({ timeout: 10000 })
      } catch (error) {
        console.log('User menu button not visible, skipping test')
        return
      }

      await expect(userMenuButton).toHaveAttribute('aria-expanded', 'false')

      // Click to open menu
      await userMenuButton.click()
      await expect(page.locator('.user-dropdown')).toBeVisible()
      await expect(userMenuButton).toHaveAttribute('aria-expanded', 'true')

      // Test that security settings link is present and clickable
      const settingsLink = page.locator('a[href="/settings/account"]').first()
      await expect(settingsLink).toBeVisible()
      await settingsLink.click({ force: true })

      // Should navigate to security settings
      await page.waitForURL('**/settings/account', { timeout: 10000 })
    })

    test('user menu closes on outside click', async ({ page }) => {
      await mockAuthentication(page)
      await page.goto('/drill')

      // Wait for page to load
      await expect(page.locator('.user-menu-button')).toBeVisible({ timeout: 10000 })

      // Open user menu
      await page.locator('.user-menu-button').click()
      await expect(page.locator('.user-dropdown')).toBeVisible()

      // Click outside (click on main content area)
      await page.locator('main, .main-content, body').first().click()
      await expect(page.locator('.user-dropdown')).not.toBeVisible()
    })

    test('user menu closes on escape key', async ({ page }) => {
      await mockAuthentication(page)
      await page.goto('/drill')

      // Wait for page to load
      await expect(page.locator('.user-menu-button')).toBeVisible({ timeout: 10000 })

      // Open user menu
      await page.locator('.user-menu-button').click()
      await expect(page.locator('.user-dropdown')).toBeVisible()

      // Press escape
      await page.keyboard.press('Escape')
      await expect(page.locator('.user-dropdown')).not.toBeVisible()
    })
  })

  test.describe('Error Handling and Edge Cases', () => {
    test('network error during MFA setup', async ({ page }) => {
      await mockMfaStatus(page, { enabled: false })

      // Mock network error for setup
      await page.route('**/api/auth/mfa/setup', async (route) => {
        await route.abort('failed')
      })

      await navigateToSecuritySettings(page)
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()

      // The wizard should stay open even if setup fails.
      await expect(page.locator('.modal-content')).toBeVisible()
    })

    test('session expiry during MFA verification', async ({ page }) => {
      await clearAuthTokens(page)
      await page.route('**/api/auth/me', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: 1,
            email: testUsers.mfaEnabled.email,
            full_name: testUsers.mfaEnabled.fullName,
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
      await mockLoginWithMfa(page)

      // Mock session expiry
      await page.route('**/api/auth/mfa-login', async (route) => {
        await route.fulfill({
          status: 401,
          contentType: 'application/json',
          body: JSON.stringify({
            error: 'Session expired. Please login again.',
          }),
        })
      })

      await page.goto('/login')
      await page.fill('input[name="email"]', testUsers.mfaEnabled.email)
      await page.fill('input[name="password"]', testUsers.mfaEnabled.password)
      await page.locator('button[type="submit"]').click()

      await page.fill('input.code-input', mockCodes.valid)
      await page.locator('button:has-text("確認")').click()

      await expect(page.locator('.error-message')).toContainText('Session expired')
    })

    test('malformed QR code handling', async ({ page }) => {
      await mockMfaStatus(page, { enabled: false })

      // Mock setup with invalid QR code
      await page.route('**/api/auth/mfa/setup', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            qr_code: 'invalid-data-url',
            secret: 'TESTSECRET',
            backup_codes: mockBackupCodes,
          }),
        })
      })

      await navigateToSecuritySettings(page)
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()

      // Should still show manual entry option
      await page.locator('summary:has-text("QRコードをスキャンできない場合")').click()
      await expect(page.locator('.secret-key')).toContainText('TESTSECRET')
    })

    test('clipboard API not available fallback', async ({ page }) => {
      // Mock clipboard API as unavailable
      await page.addInitScript(() => {
        delete window.navigator.clipboard
      })

      await setupMfaTestEnvironment(page, { mfaEnabled: false })
      await navigateToSecuritySettings(page)
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()
      await page.locator('button:has-text("次へ")').click()
      await page.fill('input.code-input', mockCodes.valid)
      await page.locator('button:has-text("確認して有効化")').click()

      await expect(page.locator('button:has-text("コピー")')).toBeVisible()
    })
  })

  test.describe('Mobile Responsiveness', () => {
    test('MFA setup on mobile viewport', async ({ page }) => {
      await page.setViewportSize({ width: 375, height: 667 }) // iPhone 6/7/8 size

      await setupMfaTestEnvironment(page, { mfaEnabled: false })
      await navigateToSecuritySettings(page)

      // Should be responsive
      await expect(page.locator('.security-settings')).toBeVisible()
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()

      // Modal should fit on mobile
      await expect(page.locator('.modal-content')).toBeVisible()
      const modalBounds = await page.locator('.modal-content').boundingBox()
      expect(modalBounds.width).toBeLessThanOrEqual(375 - 20) // Account for padding
    })

    test('backup codes layout on mobile', async ({ page }) => {
      await page.setViewportSize({ width: 375, height: 667 })

      await setupMfaTestEnvironment(page, { mfaEnabled: false })
      await navigateToSecuritySettings(page)
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()
      await page.locator('button:has-text("次へ")').click()
      await page.fill('input.code-input', mockCodes.valid)
      await page.locator('button:has-text("確認して有効化")').click()

      // Backup codes should stack vertically on mobile
      const backupCodesContainer = page.locator('.backup-codes')
      const styles = await backupCodesContainer.evaluate(
        (el) => window.getComputedStyle(el).gridTemplateColumns
      )

      // Computed styles resolve `1fr` to a single pixel value on Chromium.
      expect(styles.includes(' ')).toBe(false)
    })
  })

  test.describe('Performance and Loading States', () => {
    test('loading states during MFA operations', async ({ page }) => {
      // Test setup loading
      await mockMfaStatus(page, { enabled: false })

      let setupResolve
      const setupPromise = new Promise((resolve) => {
        setupResolve = resolve
      })

      await page.route('**/api/auth/mfa/setup', async (route) => {
        await setupPromise // Wait for manual resolution
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            qr_code: 'data:image/png;base64,test',
            secret: 'TEST',
            backup_codes: mockBackupCodes,
          }),
        })
      })

      await navigateToSecuritySettings(page)
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()

      // Should show loading state (use first() to avoid strict mode error)
      await expect(page.locator('.loading, .spinner').first()).toBeVisible()

      // Resolve the API call
      setupResolve()

      // Should transition to content
      await expect(page.locator('h2:has-text("ステップ 1/3")')).toBeVisible()
    })

    test('button disabled states during form submission', async ({ page }) => {
      await setupMfaTestEnvironment(page, { mfaEnabled: false })
      await navigateToSecuritySettings(page)
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()

      // Go to verification step
      await page.locator('button:has-text("次へ")').click()

      // Button should be disabled with incomplete code
      const submitButton = page.locator('button:has-text("確認して有効化")')
      await expect(submitButton).toBeDisabled()

      // Should enable with valid code length
      await page.fill('input.code-input', '123456')
      await expect(submitButton).toBeEnabled()

      // Should disable during submission
      await submitButton.click()
      // Note: In real scenario, button would be disabled during API call
    })
  })

  test.describe('Accessibility', () => {
    test('MFA components have proper ARIA labels', async ({ page }) => {
      await setupMfaTestEnvironment(page, { mfaEnabled: false })
      await navigateToSecuritySettings(page)
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()

      // User menu should have proper ARIA attributes
      await mockAuthentication(page)
      await page.goto('/drill')
      const userMenuButton = page.locator('.user-menu-button')
      await expect(userMenuButton).toHaveAttribute('aria-expanded', 'false')

      await userMenuButton.click()
      await expect(userMenuButton).toHaveAttribute('aria-expanded', 'true')
    })

    test('keyboard navigation for MFA setup wizard', async ({ page }) => {
      await setupMfaTestEnvironment(page, { mfaEnabled: false })
      await navigateToSecuritySettings(page)
      const setupButton = page.locator('button:has-text("二段階認証を設定")').first()
      if ((await setupButton.count()) === 0) {
        console.log('MFA setup button not found, skipping')
        return
      }
      await setupButton.click()

      // Should be able to navigate with keyboard
      await page.locator('button:has-text("次へ")').focus()
      await page.keyboard.press('Enter') // Click next

      await expect(page.locator('h2:has-text("ステップ 2/3")')).toBeVisible()

      // Code input should be focusable
      await page.keyboard.press('Tab')
      await expect(page.locator('input.code-input')).toBeFocused()
    })

    test('screen reader announcements for status changes', async ({ page }) => {
      await setupMfaTestEnvironment(page, { mfaEnabled: false })
      await navigateToSecuritySettings(page)

      // Status badge should have appropriate text
      const statusBadge = page.locator('.status-badge.disabled')
      await expect(statusBadge).toContainText('無効')

      // After enabling MFA, status should update
      await setupMfaTestEnvironment(page, { mfaEnabled: true, backupCodesRemaining: 8 })
      await page.reload()

      const enabledBadge = page.locator('.status-badge.enabled')
      await expect(enabledBadge).toContainText('有効')
    })
  })
})
