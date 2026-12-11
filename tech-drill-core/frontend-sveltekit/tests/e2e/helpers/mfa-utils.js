/**
 * MFA Test Utilities
 * 
 * This file contains helper functions for testing MFA functionality
 * including TOTP generation, API mocking, and common test patterns.
 */

import { expect } from '@playwright/test';
import { setAuthTokens } from './auth.js';

/**
 * Test user data for MFA tests
 */
export const testUsers = {
  mfaEnabled: {
    email: 'mfa-enabled@example.com',
    password: 'TestPassword123!',
    fullName: 'MFA Enabled User'
  },
  mfaDisabled: {
    email: 'mfa-disabled@example.com', 
    password: 'TestPassword123!',
    fullName: 'MFA Disabled User'
  },
  newUser: {
    email: 'new-user@example.com',
    password: 'TestPassword123!',
    fullName: 'New Test User'
  }
};

/**
 * Mock TOTP codes for testing
 */
export const mockCodes = {
  valid: '123456',
  invalid: '000000',
  expired: '999999'
};

/**
 * Mock backup codes for testing
 */
export const mockBackupCodes = [
  '1234-5678', '2345-6789', '3456-7890', '4567-8901',
  '5678-9012', '6789-0123', '7890-1234', '8901-2345'
];

/**
 * Mock QR code data URL (1x1 transparent PNG)
 */
export const mockQrCodeUrl = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==';

/**
 * Mock secret key for TOTP
 */
export const mockSecretKey = 'JBSWY3DPEHPK3PXP';

/**
 * Set up API route mocks for MFA status
 */
export async function mockMfaStatus(page, { enabled = false, backupCodesRemaining = 0 } = {}) {
  await page.route('**/api/auth/mfa/status', async route => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        enabled,
        backup_codes_remaining: backupCodesRemaining
      })
    });
  });
}

/**
 * Set up API route mocks for MFA setup
 */
export async function mockMfaSetup(page, { 
  qrCode = mockQrCodeUrl, 
  secret = mockSecretKey, 
  backupCodes = mockBackupCodes 
} = {}) {
  await page.route('**/api/auth/mfa/setup', async route => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        qr_code: qrCode,
        secret: secret,
        backup_codes: backupCodes
      })
    });
  });
}

/**
 * Set up API route mocks for MFA verification
 */
export async function mockMfaVerify(page, { success = true, message = 'MFA has been enabled successfully' } = {}) {
  await page.route('**/api/auth/mfa/verify', async route => {
    const request = route.request();
    const body = await request.postDataJSON();
    
    if (success && body.code === mockCodes.valid) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          success: true,
          message: message
        })
      });
    } else {
      await route.fulfill({
        status: 400,
        contentType: 'application/json',
        body: JSON.stringify({
          error: 'Invalid code'
        })
      });
    }
  });
}

/**
 * Set up API route mocks for backup code regeneration
 */
export async function mockBackupCodeRegeneration(page, { success = true, newBackupCodes = mockBackupCodes } = {}) {
  await page.route('**/api/auth/mfa/regenerate-backup-codes', async route => {
    const request = route.request();
    const body = await request.postDataJSON();
    
    if (success && body.code === mockCodes.valid) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          backup_codes: newBackupCodes
        })
      });
    } else {
      await route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({
          error: 'コードが正しくありません。'
        })
      });
    }
  });
}

/**
 * Set up API route mocks for MFA disable
 */
export async function mockMfaDisable(page, { success = true } = {}) {
  await page.route('**/api/auth/mfa/disable', async route => {
    const request = route.request();
    const body = await request.postDataJSON();
    
    if (success && body.code === mockCodes.valid) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          success: true,
          message: 'MFA has been disabled'
        })
      });
    } else {
      await route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({
          error: 'コードが正しくありません。'
        })
      });
    }
  });
}

/**
 * Set up API route mocks for login requiring MFA
 */
export async function mockLoginWithMfa(page, tempToken = 'temp-token-123') {
  await page.route('**/api/auth/login', async route => {
    await route.fulfill({
      status: 202,
      contentType: 'application/json',
      body: JSON.stringify({
        requires_mfa: true,
        temp_token: tempToken,
        message: 'Please enter your 2FA code'
      })
    });
  });
}

/**
 * Set up API route mocks for MFA login verification
 */
export async function mockMfaLogin(page, { success = true, user = testUsers.mfaEnabled } = {}) {
  await page.route('**/api/auth/mfa-login', async route => {
    const request = route.request();
    const body = await request.postDataJSON();
    
    if (success && (body.code === mockCodes.valid || mockBackupCodes.includes(body.code))) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          access: 'access-token-123',
          refresh: 'refresh-token-123',
          user: { id: 1, email: user.email }
        })
      });
    } else {
      await route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({
          error: 'Invalid code. 2 attempts remaining'
        })
      });
    }
  });
}

/**
 * Mock authentication for protected routes
 */
export async function mockAuthentication(page, user = testUsers.mfaEnabled) {
  // Create proper JWT token
  const now = Math.floor(Date.now() / 1000);
  const exp = now + 3600; // 1 hour from now
  const payload = {
    exp: exp,
    iat: now,
    user_id: 1,
    email: user.email
  };
  
  const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
  const payloadEncoded = btoa(JSON.stringify(payload));
  const mockToken = `${header}.${payloadEncoded}.mock_signature`;

  await setAuthTokens(page, {
    accessToken: mockToken,
    refreshToken: 'mock-refresh-token-123'
  });

  // Mock the auth/me endpoint that's called by authService.checkAuth()
  await page.route('**/api/auth/me', async route => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 1,
        email: user.email,
        full_name: user.fullName,
        oauth_provider: null,
        locale: 'ja'
      })
    });
  });
  
  // Also mock token refresh endpoint in case it gets called
  await page.route('**/api/auth/refresh', async route => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        access: mockToken,
        refresh: 'mock-refresh-token-123'
      })
    });
  });
}

/**
 * Navigate to security settings page with authentication
 */
export async function navigateToSecuritySettings(page) {
  await mockAuthentication(page);
  await page.goto('/settings/account');
  // Wait for page to load and look for any security-related heading
  const heading = page.locator('h1, h2').filter({ hasText: /アカウント|セキュリティ|Account|Security/i }).first();
  await expect(heading).toBeVisible({ timeout: 10000 });
}

/**
 * Complete MFA setup wizard with valid code
 */
export async function completeMfaSetup(page, code = mockCodes.valid) {
  // Ensure we're on step 1
  await expect(page.locator('h2:has-text("ステップ 1/3: 認証アプリの設定")')).toBeVisible({ timeout: 5000 });
  
  // Go to step 2
  const nextButton = page.locator('button:has-text("次へ")').first();
  await nextButton.click();
  
  // Wait for step 2 (確認)
  await expect(page.locator('h2:has-text("ステップ 2/3: 確認")')).toBeVisible({ timeout: 5000 });
  
  // Enter code and verify (MFACodeInput component)
  const codeInput = page.locator('input.code-input').first();
  await codeInput.fill(code);
  
  const verifyButton = page.locator('button:has-text("確認して有効化")').first();
  await verifyButton.click();
  
  // Should reach step 3 (バックアップコード)
  await expect(page.locator('h2:has-text("ステップ 3/3: バックアップコード")')).toBeVisible({ timeout: 5000 });
  
  // Complete setup
  const completeButton = page.locator('button:has-text("完了"), button:has-text("設定完了"), button.primary-button').last();
  await completeButton.click();
  
  // Modal should close
  await expect(page.locator('.modal-overlay')).not.toBeVisible({ timeout: 5000 });
}

/**
 * Perform login requiring MFA
 */
export async function loginWithMfa(page, user = testUsers.mfaEnabled, mfaCode = mockCodes.valid) {
  await page.goto('/login');
  
  // Regular login
  await page.fill('input[name="email"]', user.email);
  await page.fill('input[name="password"]', user.password);
  await page.getByRole('button', { name: 'ログイン', exact: true }).click();
  
  // Should show MFA form
  await expect(page.locator('h2:has-text("二段階認証")')).toBeVisible();
  
  // Enter MFA code
  await page.fill('input.code-input', mfaCode);
  await page.getByRole('button', { name: '確認', exact: true }).click();
}

/**
 * Open user menu and verify security settings link
 */
export async function openUserMenuAndCheckSecurityLink(page) {
  // Ensure authentication is set up
  await mockAuthentication(page);
  
  await page.locator('.user-menu-button').click();
  await expect(page.locator('.user-dropdown')).toBeVisible();
  await expect(page.locator('a[href="/settings/account"]')).toBeVisible();
}

/**
 * Assert MFA enabled state in security settings
 */
export async function assertMfaEnabled(page, backupCodesCount = 6) {
  // Wait for MFA section to be visible
  const mfaSection = page.locator('.security-card').filter({ has: page.locator('h2:has-text("二段階認証")') });
  await expect(mfaSection).toBeVisible({ timeout: 10000 });
  
  // Check status badge
  await expect(page.locator('.status-badge.enabled')).toBeVisible();
  await expect(page.locator('.status-badge.enabled')).toContainText('有効');
  
  // Check backup codes count
  await expect(page.locator(`p:has-text("残りのバックアップコード: ${backupCodesCount}個")`)).toBeVisible();
  
  // Check disable button
  await expect(page.locator('button:has-text("二段階認証を無効化")')).toBeVisible();
}

/**
 * Assert MFA disabled state in security settings
 */
export async function assertMfaDisabled(page) {
  await expect(page.locator('.status-badge.disabled:has-text("無効")')).toBeVisible();
  await expect(page.locator('button:has-text("二段階認証を設定")')).toBeVisible();
}

/**
 * Test QR code functionality
 */
export async function testQrCodeDisplay(page) {
  await expect(page.locator('img[alt="QR Code"]')).toBeVisible();
  
  // Test manual entry section
  await page.locator('summary:has-text("QRコードをスキャンできない場合")').click();
  await expect(page.locator('.secret-key')).toBeVisible();
  await expect(page.locator('.secret-key')).toContainText(mockSecretKey);
}

/**
 * Test backup codes display and functionality
 */
export async function testBackupCodesDisplay(page) {
  await expect(page.locator('.backup-code')).toHaveCount(8);
  await expect(page.locator('button:has-text("ダウンロード")')).toBeVisible();
  await expect(page.locator('button:has-text("コピー")')).toBeVisible();
  
  // Test copy functionality
  await page.locator('button:has-text("コピー")').click();
  await expect(page.locator('button:has-text("コピーしました")')).toBeVisible();
}

/**
 * Test MFA code input validation
 */
export async function testMfaCodeInput(page) {
  const codeInput = page.locator('input.code-input');
  
  // Test digit-only validation
  await codeInput.fill('abcd123456789');
  await expect(codeInput).toHaveValue('123456');
  
  // Test length limitation
  await codeInput.fill('12345678901234567890');
  await expect(codeInput).toHaveValue('123456');
  
  // Test empty input
  await codeInput.fill('');
  await expect(codeInput).toHaveValue('');
}

/**
 * Set up comprehensive MFA test environment
 */
export async function setupMfaTestEnvironment(page, options = {}) {
  const {
    mfaEnabled = false,
    backupCodesRemaining = 0,
    setupSuccess = true,
    verifySuccess = true,
    disableSuccess = true,
    loginSuccess = true
  } = options;
  
  // Set up authentication first
  await mockAuthentication(page);
  
  // Mock all MFA-related APIs
  await mockMfaStatus(page, { enabled: mfaEnabled, backupCodesRemaining });
  await mockMfaSetup(page);
  await mockMfaVerify(page, { success: verifySuccess });
  await mockMfaDisable(page, { success: disableSuccess });
  await mockBackupCodeRegeneration(page);
  await mockLoginWithMfa(page);
  await mockMfaLogin(page, { success: loginSuccess });
}

/**
 * Generate a realistic TOTP code (for testing with real TOTP libraries)
 * Note: This is a simple implementation for testing purposes
 */
export function generateMockTotp(secret = mockSecretKey, timeWindow = Math.floor(Date.now() / 30000)) {
  // This is a simplified version for testing
  // In real scenarios, you'd use a proper TOTP library like speakeasy
  const digits = (timeWindow % 1000000).toString().padStart(6, '0');
  return digits;
}

/**
 * Wait for element with timeout and better error messages
 */
export async function waitForElementWithTimeout(page, selector, timeout = 5000) {
  try {
    await page.waitForSelector(selector, { timeout });
  } catch (error) {
    throw new Error(`Element "${selector}" not found within ${timeout}ms`);
  }
}

/**
 * Common assertions for modal visibility
 */
export async function assertModalVisible(page, titleText) {
  await expect(page.locator('.modal-overlay')).toBeVisible();
  await expect(page.locator(`h2:has-text("${titleText}")`)).toBeVisible();
}

/**
 * Common assertions for modal hidden
 */
export async function assertModalHidden(page) {
  await expect(page.locator('.modal-overlay')).not.toBeVisible();
}
