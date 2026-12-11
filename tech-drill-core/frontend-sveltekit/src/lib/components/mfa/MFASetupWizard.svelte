<script>
  import { onMount } from 'svelte'
  import api from '$lib/api'
  import { t, uiLocale } from '$lib/i18n.js'
  import MFACodeInput from './MFACodeInput.svelte'
  import BackupCodeDisplay from './BackupCodeDisplay.svelte'

  let { oncancel = () => {}, oncomplete = () => {} } = $props()

  let setupStep = $state(1)
  let qrCodeUrl = $state('')
  let secretKey = $state('')
  let backupCodes = $state([])
  let verificationCode = $state('')
  let setupError = $state('')
  let isLoading = $state(false)

  onMount(() => {
    startSetup()
  })

  async function startSetup() {
    isLoading = true
    try {
      const response = await api.post('/auth/mfa/setup')
      qrCodeUrl = response.data.qr_code
      secretKey = response.data.secret
      backupCodes = response.data.backup_codes
    } catch (error) {
      setupError = t($uiLocale, 'security.setupFailed')
      console.error('MFA setup failed:', error)
    } finally {
      isLoading = false
    }
  }

  async function verifyAndEnable() {
    isLoading = true
    setupError = ''

    try {
      const response = await api.post('/auth/mfa/verify', {
        code: verificationCode,
      })

      if (response.data.success) {
        setupStep = 3 // バックアップコード表示へ
      }
    } catch (error) {
      setupError = `${t($uiLocale, 'security.invalidCode')} ${t($uiLocale, 'security.tryAgain')}`
    } finally {
      isLoading = false
    }
  }

  function handleCancel() {
    oncancel()
  }

  function handleComplete() {
    oncomplete()
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div
  class="modal-overlay"
  onclick={(e) => e.target === e.currentTarget && handleCancel()}
  onkeydown={(event) => {
    if (event.key === 'Escape') {
      event.preventDefault()
      handleCancel()
    }
  }}
  role="button"
  tabindex="0"
  aria-label="MFA設定モーダルを閉じる"
>
  <div class="modal-content">
    {#if isLoading && setupStep === 1}
      <div class="loading">
        <div class="spinner"></div>
        <p>{t($uiLocale, 'common.preparing')}</p>
      </div>
    {:else if setupStep === 1}
      <h2>{t($uiLocale, 'security.setupStep1Title')}</h2>
      <div class="security-warning">
        <strong>{t($uiLocale, 'security.setupSecurityWarning')}</strong>
        <ul>
          <li>{t($uiLocale, 'security.setupRisk1')}</li>
          <li>{t($uiLocale, 'security.setupRisk2')}</li>
          <li>{t($uiLocale, 'security.setupRisk3')}</li>
        </ul>
      </div>
      <p>{t($uiLocale, 'security.setupScanPrompt')}</p>

      <div class="qr-section">
        <img src={qrCodeUrl} alt="QR Code" />

        <details class="manual-entry">
          <summary>{t($uiLocale, 'security.manualEntrySummary')}</summary>
          <p>{t($uiLocale, 'security.manualEntryPrompt')}</p>
          <code class="secret-key">{secretKey}</code>
        </details>
      </div>

      <div class="app-suggestions">
        <p>{t($uiLocale, 'security.suggestedApps')}</p>
        <ul>
          <li>Google Authenticator</li>
          <li>Microsoft Authenticator</li>
          <li>Authy</li>
          <li>1Password</li>
        </ul>
      </div>

      <div class="button-group">
        <button class="secondary-button ui-btn-mobile-full" onclick={handleCancel}>
          {t($uiLocale, 'common.cancel')}
        </button>
        <button class="primary-button ui-btn-mobile-full" onclick={() => (setupStep = 2)}>
          {t($uiLocale, 'security.next')}
        </button>
      </div>
    {:else if setupStep === 2}
      <h2>{t($uiLocale, 'security.setupStep2Title')}</h2>
      <p>{t($uiLocale, 'mfa.appPrompt')}</p>

      <MFACodeInput bind:value={verificationCode} />

      {#if setupError}
        <p class="error">{setupError}</p>
      {/if}

      <div class="button-group">
        <button class="secondary-button ui-btn-mobile-full" onclick={() => (setupStep = 1)}>
          {t($uiLocale, 'security.goBack')}
        </button>
        <button
          class="primary-button ui-btn-mobile-full"
          onclick={verifyAndEnable}
          disabled={verificationCode.length !== 6 || isLoading}
        >
          {isLoading ? t($uiLocale, 'mfa.verifying') : t($uiLocale, 'security.verifyAndEnable')}
        </button>
      </div>
    {:else if setupStep === 3}
      <h2>{t($uiLocale, 'security.setupStep3Title')}</h2>
      <p class="warning">
        {t($uiLocale, 'security.setupBackupCodesWarning')}
      </p>

      <BackupCodeDisplay codes={backupCodes} />

      <div class="button-group">
        <button class="primary-button full-width ui-btn-mobile-full" onclick={handleComplete}>
          {t($uiLocale, 'security.done')}
        </button>
      </div>
    {/if}
  </div>
</div>

<style>
  .modal-overlay {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    bottom: 0;
    background-color: rgba(0, 0, 0, 0.5);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 1000;
  }

  .modal-content {
    background: white;
    border-radius: 0.5rem;
    padding: 2rem;
    max-width: 500px;
    width: 90%;
    max-height: 90vh;
    overflow-y: auto;
  }

  .modal-content h2 {
    margin: 0 0 1rem 0;
  }

  .loading {
    text-align: center;
    padding: 2rem;
  }

  .spinner {
    width: 2rem;
    height: 2rem;
    border: 3px solid #f3f4f6;
    border-top: 3px solid #3b82f6;
    border-radius: 50%;
    animation: spin 1s linear infinite;
    margin: 0 auto 1rem;
  }

  @keyframes spin {
    0% {
      transform: rotate(0deg);
    }
    100% {
      transform: rotate(360deg);
    }
  }

  /* QRコード */
  .qr-section {
    text-align: center;
    margin: 2rem 0;
  }

  .qr-section img {
    width: 200px;
    height: 200px;
    margin: 0 auto;
    border: 1px solid #e5e7eb;
    padding: 1rem;
    border-radius: 0.5rem;
  }

  .manual-entry {
    margin-top: 1rem;
    text-align: left;
  }

  .manual-entry summary {
    cursor: pointer;
    color: #3b82f6;
    font-size: 0.875rem;
  }

  .secret-key {
    display: block;
    background: #f3f4f6;
    padding: 1rem;
    border-radius: 0.25rem;
    font-family: monospace;
    margin-top: 0.5rem;
    word-break: break-all;
    user-select: all;
  }

  /* アプリ提案 */
  .app-suggestions {
    background: #f9fafb;
    padding: 1rem;
    border-radius: 0.375rem;
    margin-top: 1rem;
  }

  .app-suggestions p {
    margin: 0 0 0.5rem 0;
    font-weight: 500;
  }

  .app-suggestions ul {
    margin: 0;
    padding-left: 1.5rem;
  }

  .app-suggestions li {
    margin: 0.25rem 0;
  }

  /* 警告 */
  .warning {
    background: #fef3c7;
    border: 1px solid #fbbf24;
    border-radius: 0.375rem;
    padding: 1rem;
    margin-bottom: 1rem;
    color: #92400e;
  }

  .security-warning {
    background: #fef2f2;
    border: 1px solid #fecaca;
    border-radius: 0.375rem;
    padding: 1rem;
    margin-bottom: 1rem;
    color: #991b1b;
  }

  .security-warning strong {
    display: block;
    margin-bottom: 0.5rem;
  }

  .security-warning ul {
    margin: 0;
    padding-left: 1.5rem;
  }

  .security-warning li {
    margin: 0.25rem 0;
  }

  .error {
    color: #dc2626;
    font-size: 0.875rem;
    margin-top: 0.5rem;
    text-align: center;
  }

  /* ボタン */
  .button-group {
    display: flex;
    gap: 1rem;
    justify-content: flex-end;
    margin-top: 1.5rem;
  }

  .primary-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 0.5rem 1rem;
    background-color: #3b82f6;
    color: white;
    border: none;
    border-radius: 0.375rem;
    font-weight: 500;
    cursor: pointer;
    transition: background-color 0.2s;
    box-sizing: border-box;
  }

  .primary-button:hover:not(:disabled) {
    background-color: #2563eb;
  }

  .primary-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .primary-button.full-width {
    width: 100%;
  }

  .secondary-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 0.5rem 1rem;
    background-color: white;
    color: #374151;
    border: 1px solid #d1d5db;
    border-radius: 0.375rem;
    font-weight: 500;
    cursor: pointer;
    transition: all 0.2s;
    box-sizing: border-box;
  }

  .secondary-button:hover {
    background-color: #f9fafb;
  }

  @media (max-width: 640px) {
    .button-group {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      justify-content: stretch;
    }

    .button-group :global(.ui-btn-mobile-full) {
      width: 100%;
      box-sizing: border-box;
      justify-content: center;
    }

    .button-group .full-width {
      grid-column: 1 / -1;
    }
  }
</style>
