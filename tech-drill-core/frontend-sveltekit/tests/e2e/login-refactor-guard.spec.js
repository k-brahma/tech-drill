import { test, expect } from '@playwright/test';

test.describe('Login Refactor Guard', () => {
  test.beforeEach(async ({ page }) => {
    await page.route('**/api/**', async (route) => {
      const url = route.request().url();

      if (url.includes('/api/csrf/')) {
        await route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
        return;
      }

      if (url.includes('/api/auth/me')) {
        await route.fulfill({
          status: 401,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'Not authenticated' })
        });
        return;
      }

      if (url.includes('/api/auth/refresh')) {
        await route.fulfill({
          status: 401,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'Refresh token is invalid' })
        });
        return;
      }

      await route.fulfill({ status: 404, contentType: 'application/json', body: '{}' });
    });

    await page.goto('/login');
  });

  test('keeps the login page login-only', async ({ page }) => {
    await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible({ timeout: 15000 });
    await expect(page.locator('input[name="email"]')).toBeVisible();
    await expect(page.locator('input[name="password"]')).toBeVisible();
    await expect(page.locator('input[name="fullName"]')).toHaveCount(0);
    await expect(page.getByRole('button', { name: '登録する' })).toHaveCount(0);
    await expect(page.locator('button.google-button')).toHaveCount(0);
  });

  test('switches to MFA form and supports backup code formatting', async ({ page }) => {
    await page.route('**/api/auth/login*', async (route) => {
      await route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify({
          requires_mfa: true,
          temp_token: 'temp-token-for-e2e'
        })
      });
    });

    await page.fill('input[name="email"]', 'mfa-user@example.com');
    await page.fill('input[name="password"]', 'Password123!');
    await page.getByRole('button', { name: 'ログイン', exact: true }).click();

    await expect(page.getByRole('heading', { name: '二段階認証' })).toBeVisible();
    await page.getByRole('button', { name: 'バックアップコードを使用' }).click();

    const backupInput = page.locator('input.backup-code-input');
    await expect(backupInput).toBeVisible();
    await backupInput.fill('12345678');
    await expect(backupInput).toHaveValue('1234-5678');

    await page.getByRole('button', { name: '認証アプリのコードを使用' }).click();
    await expect(page.locator('input.code-input')).toBeVisible();
  });
});
