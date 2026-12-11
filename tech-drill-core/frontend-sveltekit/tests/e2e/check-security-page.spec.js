import { test, expect } from '@playwright/test';
import { setupAuth } from './helpers/auth.js';

test.describe('Security Settings Page', () => {
  test('should check if security page exists and has password change section', async ({ page, context }) => {
    await setupAuth(page, context);

    // Mock MFA status endpoint
    await page.route('**/api/auth/mfa/status', async route => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ is_enabled: false })
      });
    });

    await page.goto('/settings/account');
    await page.waitForLoadState('networkidle');

    // パスワード関連のテキストを探す
    const content = await page.content();
    const hasPasswordJapanese = content.includes('パスワード');
    const hasPasswordEnglish = content.toLowerCase().includes('password');

    expect(hasPasswordJapanese || hasPasswordEnglish).toBeTruthy();
  });
});
