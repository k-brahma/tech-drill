import { test, expect } from '@playwright/test';

test.describe('Authentication', () => {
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

  test('should display login form', async ({ page }) => {
    await expect(page.locator('input[name="email"]')).toBeVisible({ timeout: 15000 });
    await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible({ timeout: 15000 });
    await expect(page.locator('input[name="password"]')).toBeVisible({ timeout: 15000 });
    await expect(page.getByRole('button', { name: 'ログイン', exact: true })).toBeVisible({ timeout: 15000 });
  });

  test('should show validation errors for empty form', async ({ page }) => {
    await page.getByRole('button', { name: 'ログイン', exact: true }).click();

    const emailInput = page.locator('input[name="email"]');
    const emailValidationMessage = await emailInput.evaluate((el) => el.validationMessage);
    expect(emailValidationMessage).toBeTruthy();
  });

  test('should not expose account registration', async ({ page }) => {
    await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible({ timeout: 15000 });
    await expect(page.getByRole('button', { name: '新しくアカウントを作成する' })).toHaveCount(0);
    await expect(page.locator('input[name="fullName"]')).toHaveCount(0);
    await expect(page.getByRole('button', { name: '登録する' })).toHaveCount(0);
  });

  test('should show error for invalid credentials', async ({ page }) => {
    await page.route('**/api/auth/login*', async (route) => {
      await route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Invalid credentials' })
      });
    });

    await page.fill('input[name="email"]', 'test@example.com');
    await page.fill('input[name="password"]', 'wrongpassword');
    await page.getByRole('button', { name: 'ログイン', exact: true }).click();

    // Message is localized: ja「メールアドレスまたはパスワードが正しくありません。」/
    // en "The email address or password is incorrect."
    await expect(page.locator('.error-message')).toContainText(
      /正しくありません|incorrect|invalid|credential/i
    );
  });

  test('should not expose Google OAuth button', async ({ page }) => {
    await expect(page.locator('button.google-button')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Google でログイン' })).toHaveCount(0);
  });
});
