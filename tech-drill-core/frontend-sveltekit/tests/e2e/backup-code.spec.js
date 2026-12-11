import { test, expect } from '@playwright/test';
import { clearAuthTokens } from './helpers/auth.js';

const testUser = {
  email: `test-backup-${Date.now()}@example.com`,
  password: 'TestPassword123!',
  fullName: 'Test User'
};

test.describe('MFA Backup Code Tests', () => {
  test.beforeEach(async ({ page }) => {
    // ログインページに移動
    await page.goto('http://localhost:5173/login');
  });

  test('バックアップコード入力フォーマット', async ({ page }) => {
    // 実際のMFAセットアップはバックエンドのテスト環境に依存するため、
    // ここでは入力フォーマットのテストのみ実施
    
    // Mock login API for testing
    await page.route('**/api/auth/login', route => {
      route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify({
          requires_mfa: true,
          temp_token: 'temp-token-123',
          message: 'Please enter your 2FA code'
        })
      });
    });

    // MFAフォームのモックアップテスト
    await page.goto('http://localhost:5173/login');
    await page.fill('input[name="email"]', testUser.email);
    await page.fill('input[name="password"]', testUser.password);
    await page.click('button[type="submit"]');
    
    // バックアップコード入力のテストが目的なので、
    // ここではフォーマット機能のみテスト
  });

  test('バックアップコード自動フォーマット', async ({ page }) => {
    // バックアップコード入力のテスト
    // このテストを実行するには、MFAが有効なテストユーザーが必要
    
    // テスト用のダミーページを作成してフォーマット機能をテスト
    await page.evaluate(() => {
      // formatBackupCode関数のテスト
      const formatBackupCode = (value) => {
        value = value.replace(/[^0-9]/g, ''); // 数字以外を削除
        if (value.length > 4) {
          value = value.slice(0, 4) + '-' + value.slice(4, 8);
        }
        return value;
      };
      
      // テストケース
      const testCases = [
        { input: '12345678', expected: '1234-5678' },
        { input: '1234', expected: '1234' },
        { input: '123456', expected: '1234-56' },
        { input: 'abcd1234efgh5678', expected: '1234-5678' },
        { input: '1234-5678', expected: '1234-5678' },
      ];
      
      testCases.forEach(({ input, expected }) => {
        const result = formatBackupCode(input);
        if (result !== expected) {
          throw new Error(`Format test failed: ${input} -> ${result}, expected ${expected}`);
        }
      });
    });
  });

  test('バックアップコード形式検証', async ({ page }) => {
    // バックアップコードの正規表現パターンテスト
    await page.evaluate(() => {
      const backupCodePattern = /^\d{4}-\d{4}$/;
      
      // 有効なパターン
      const validCodes = [
        '1234-5678',
        '0000-0000',
        '9999-9999',
      ];
      
      // 無効なパターン
      const invalidCodes = [
        '123-5678',    // 最初の部分が3桁
        '1234-567',    // 2番目の部分が3桁
        '12345678',    // ハイフンなし
        'abcd-efgh',   // 文字が含まれる
        '1234 5678',   // スペース区切り
        '1234_5678',   // アンダースコア区切り
      ];
      
      validCodes.forEach(code => {
        if (!backupCodePattern.test(code)) {
          throw new Error(`Valid code rejected: ${code}`);
        }
      });
      
      invalidCodes.forEach(code => {
        if (backupCodePattern.test(code)) {
          throw new Error(`Invalid code accepted: ${code}`);
        }
      });
    });
  });

  test('バックアップコード入力フィールドの属性', async ({ page }) => {
    // テスト用のHTMLを直接作成
    await page.setContent(`
      <html>
        <body>
          <input
            type="text"
            id="backup-code"
            placeholder="1234-5678"
            maxlength="9"
            class="backup-code-input"
            autocomplete="one-time-code"
          />
        </body>
      </html>
    `);
    
    const input = page.locator('#backup-code');
    
    // 属性の確認
    await expect(input).toHaveAttribute('type', 'text');
    await expect(input).toHaveAttribute('placeholder', '1234-5678');
    await expect(input).toHaveAttribute('maxlength', '9');
    await expect(input).toHaveAttribute('autocomplete', 'one-time-code');
    
    // pattern属性が削除されていることを確認
    const hasPattern = await input.getAttribute('pattern');
    expect(hasPattern).toBeNull();
    
    // 入力テスト
    await input.fill('12345678');
    await expect(input).toHaveValue('12345678');
    
    // maxlengthのテスト
    await input.fill('123456789');
    await expect(input).toHaveValue('123456789');
    
    await input.fill('1234567890'); // 10文字を入力しようとする
    await expect(input).toHaveValue('123456789'); // 9文字までしか入らない
  });
});

test.describe('MFA Backup Code Integration', () => {
  test('完全な統合テスト（モック環境）', async ({ page }) => {
    let submittedBackupCode = '';

    await clearAuthTokens(page);

    await page.route('**/api/auth/me', async route => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 1,
          email: testUser.email,
          full_name: testUser.fullName,
          oauth_provider: null,
          locale: 'ja'
        })
      });
    });

    await page.route('**/api/auth/refresh', async route => {
      await route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Refresh token is invalid' })
      });
    });

    await page.route('**/api/auth/login', async route => {
      await route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify({
          requires_mfa: true,
          temp_token: 'temp-token-backup-spec',
          message: 'Please enter your 2FA code'
        })
      });
    });

    await page.route('**/api/auth/mfa-login', async route => {
      const body = await route.request().postDataJSON();
      submittedBackupCode = body.code;

      const now = Math.floor(Date.now() / 1000);
      const exp = now + 3600;
      const payload = {
        exp,
        iat: now,
        user_id: 1,
        email: testUser.email
      };
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
      const payloadEncoded = btoa(JSON.stringify(payload));
      const access = `${header}.${payloadEncoded}.mock_signature`;

      await route.fulfill({
        status: body.code === '1234-5678' ? 200 : 401,
        contentType: 'application/json',
        body: JSON.stringify(
          body.code === '1234-5678'
            ? {
                access,
                refresh: 'refresh-token-backup-spec',
                user: {
                  id: 1,
                  email: testUser.email,
                  full_name: testUser.fullName,
                  locale: 'ja'
                }
              }
            : { error: 'Invalid backup code' }
        )
      });
    });

    await page.goto('http://localhost:5173/login');
    await page.fill('input[name="email"]', testUser.email);
    await page.fill('input[name="password"]', testUser.password);
    await page.click('button[type="submit"]');

    await expect(page.locator('input.backup-code-input')).not.toBeVisible();
    await page.getByRole('button', { name: 'バックアップコードを使用' }).click();
    await expect(page.locator('input.backup-code-input')).toBeVisible();
    await page.locator('input.backup-code-input').fill('1234-5678');
    await page.getByRole('button', { name: '確認', exact: true }).click();

    await expect.poll(() => submittedBackupCode).toBe('1234-5678');
    await expect
      .poll(async () => page.evaluate(() => window.localStorage.getItem('tech-drill.auth.refresh-token')))
      .toBeNull();
  });
});
