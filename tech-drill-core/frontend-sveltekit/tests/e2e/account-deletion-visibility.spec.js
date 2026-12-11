import { test, expect } from '@playwright/test';
import { setupAuth } from './helpers/auth.js';

test.describe('Account deletion controls', () => {
  test('shows account deletion controls on account settings', async ({ page, context }) => {
    await setupAuth(page, context, {
      user: {
        email: 'test@example.com',
      },
    });

    await page.route('**/api/auth/mfa/status', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ is_enabled: false }),
      });
    });

    await page.goto('/settings/account');

    await expect(page.getByRole('heading', { name: 'アカウント削除' })).toBeVisible();
    await expect(page.getByLabel('確認のためメールアドレスを入力')).toBeVisible();
    await expect(page.getByRole('button', { name: '確認メールを送信' })).toBeVisible();
  });
});
