<script>
  import { onMount } from 'svelte'
  import api from '$lib/api'
  import { t, uiLocale } from '$lib/i18n.js'
  import MFASetupWizard from '$lib/components/mfa/MFASetupWizard.svelte'
  import BackupCodeDisplay from '$lib/components/mfa/BackupCodeDisplay.svelte'

  let { user } = $props()

  let mfaEnabled = $state(false)
  let backupCodesCount = $state(0)
  let showSetupModal = $state(false)
  let showDisableModal = $state(false)
  let disableCode = $state('')
  let disableError = $state('')
  let isLoading = $state(true)
  let confirmDisable = $state(false)
  let showRegenerateModal = $state(false)
  let regenerateCode = $state('')
  let regenerateError = $state('')
  let newBackupCodes = $state([])

  onMount(() => {
    checkMFAStatus()
  })

  async function checkMFAStatus() {
    try {
      const response = await api.get('/auth/mfa/status')
      mfaEnabled = response.data.enabled
      backupCodesCount = response.data.backup_codes_remaining
    } catch (error) {
      console.error('Failed to check MFA status:', error)
    } finally {
      isLoading = false
    }
  }

  async function disableMfa() {
    try {
      await api.post('/auth/mfa/disable', {
        code: disableCode,
      })

      mfaEnabled = false
      showDisableModal = false
      disableCode = ''
      disableError = ''
      confirmDisable = false
    } catch (error) {
      disableError = t($uiLocale, 'security.invalidCode')
    }
  }

  function handleSetupComplete() {
    showSetupModal = false
    checkMFAStatus()
  }

  async function regenerateBackupCodes() {
    try {
      const response = await api.post('/auth/mfa/regenerate-backup-codes', {
        code: regenerateCode,
      })

      newBackupCodes = response.data.backup_codes
      regenerateCode = ''
      regenerateError = ''
      checkMFAStatus()
    } catch (error) {
      regenerateError = t($uiLocale, 'security.invalidCode')
    }
  }
</script>

<div class="security-card">
  <div class="card-header">
    <h2>{t($uiLocale, 'security.mfaTitle')}</h2>
    {#if !isLoading}
      {#if mfaEnabled}
        <span class="status-badge enabled">{t($uiLocale, 'security.statusEnabled')}</span>
      {:else}
        <span class="status-badge disabled">{t($uiLocale, 'security.statusDisabled')}</span>
      {/if}
    {/if}
  </div>

  <div class="card-content">
    {#if isLoading}
      <div class="loading">{t($uiLocale, 'common.loading')}</div>
    {:else if user.oauth_provider}
      <p class="info-message">
        {t($uiLocale, 'security.mfaProviderManaged', { provider: user.oauth_provider })}
      </p>
    {:else if !mfaEnabled}
      <p class="description">
        {t($uiLocale, 'security.mfaDisabledDescription')}
      </p>
      <button
        class="action-button primary ui-btn-mobile-full"
        onclick={() => (showSetupModal = true)}
      >
        {t($uiLocale, 'security.setupMfa')}
      </button>
    {:else}
      <p class="description">
        {t($uiLocale, 'security.mfaEnabledDescription')}
      </p>
      <p>{t($uiLocale, 'security.backupCodesRemaining', { count: `${backupCodesCount}` })}</p>
      <div class="mfa-actions">
        <button class="action-button secondary" onclick={() => (showRegenerateModal = true)}>
          {t($uiLocale, 'security.regenerateBackupCodes')}
        </button>
        <button class="action-button danger" onclick={() => (showDisableModal = true)}>
          {t($uiLocale, 'security.disableMfa')}
        </button>
      </div>
    {/if}
  </div>
</div>

<!-- MFA設定モーダル -->
{#if showSetupModal}
  <MFASetupWizard oncomplete={handleSetupComplete} oncancel={() => (showSetupModal = false)} />
{/if}

<!-- MFA無効化モーダル -->
{#if showDisableModal}
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div
    class="modal-overlay"
    onclick={(e) => {
      if (e.target === e.currentTarget) showDisableModal = false
    }}
    onkeydown={(e) => {
      if (e.key === 'Escape') {
        showDisableModal = false
      }
    }}
    role="button"
    tabindex="0"
    aria-label="MFA無効化モーダルを閉じる"
  >
    <div class="modal-content">
      {#if !confirmDisable}
        <h2>{t($uiLocale, 'security.disableMfaTitle')}</h2>
        <div class="danger-warning">
          <strong>{t($uiLocale, 'security.importantWarning')}</strong>
          <p>{t($uiLocale, 'security.disableWarningIntro')}</p>
          <ul>
            <li>{t($uiLocale, 'security.disableRisk1')}</li>
            <li>{t($uiLocale, 'security.disableRisk2')}</li>
            <li>{t($uiLocale, 'security.disableRisk3')}</li>
            <li>{t($uiLocale, 'security.disableRisk4')}</li>
          </ul>
          <p><strong>{t($uiLocale, 'security.disableWarningConfirm')}</strong></p>
        </div>

        <div class="button-group">
          <button class="secondary-button" onclick={() => (showDisableModal = false)}>
            {t($uiLocale, 'common.cancel')}
          </button>
          <button class="danger-button" onclick={() => (confirmDisable = true)}>
            {t($uiLocale, 'security.proceedWithRisk')}
          </button>
        </div>
      {:else}
        <h2>{t($uiLocale, 'security.enterCodeTitle')}</h2>
        <p>{t($uiLocale, 'security.enterCodeDescription')}</p>

        <input
          type="text"
          bind:value={disableCode}
          placeholder="000000"
          maxlength="6"
          pattern="[0-9]{6}"
          class="code-input"
          autocomplete="one-time-code"
        />

        {#if disableError}
          <p class="error">{disableError}</p>
        {/if}

        <div class="button-group">
          <button
            class="secondary-button"
            onclick={() => {
              confirmDisable = false
              disableCode = ''
              disableError = ''
            }}
          >
            {t($uiLocale, 'security.goBack')}
          </button>
          <button class="danger-button" onclick={disableMfa} disabled={disableCode.length !== 6}>
            {t($uiLocale, 'security.confirmDisable')}
          </button>
        </div>
      {/if}
    </div>
  </div>
{/if}

<!-- バックアップコード再生成モーダル -->
{#if showRegenerateModal}
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div
    class="modal-overlay"
    onclick={(e) => {
      if (e.target === e.currentTarget) showRegenerateModal = false
    }}
    onkeydown={(e) => {
      if (e.key === 'Escape') {
        showRegenerateModal = false
      }
    }}
    role="button"
    tabindex="0"
    aria-label="バックアップコード再生成モーダルを閉じる"
  >
    <div class="modal-content">
      {#if newBackupCodes.length === 0}
        <h2>{t($uiLocale, 'security.regenerateTitle')}</h2>
        <div class="warning">
          {t($uiLocale, 'security.regenerateWarning')}
        </div>

        <p>{t($uiLocale, 'security.regenerateDescription')}</p>

        <input
          type="text"
          bind:value={regenerateCode}
          placeholder="000000"
          maxlength="6"
          pattern="[0-9]{6}"
          class="code-input"
          autocomplete="one-time-code"
        />

        {#if regenerateError}
          <p class="error">{regenerateError}</p>
        {/if}

        <div class="button-group">
          <button class="secondary-button" onclick={() => (showRegenerateModal = false)}>
            {t($uiLocale, 'common.cancel')}
          </button>
          <button
            class="primary-button"
            onclick={regenerateBackupCodes}
            disabled={regenerateCode.length !== 6}
          >
            {t($uiLocale, 'security.regenerate')}
          </button>
        </div>
      {:else}
        <h2>{t($uiLocale, 'security.newBackupCodesTitle')}</h2>
        <p class="warning">
          {t($uiLocale, 'security.newBackupCodesWarning')}
        </p>

        <BackupCodeDisplay codes={newBackupCodes} />

        <div class="button-group">
          <button
            class="primary-button full-width"
            onclick={() => {
              showRegenerateModal = false
              newBackupCodes = []
            }}
          >
            {t($uiLocale, 'security.done')}
          </button>
        </div>
      {/if}
    </div>
  </div>
{/if}

<style>
  .security-card {
    background: white;
    border: 1px solid var(--border-color, #e5e7eb);
    border-radius: 0.5rem;
    overflow: hidden;
    margin-bottom: 1.5rem;
  }

  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 1.25rem 1.5rem;
    background-color: var(--bg-secondary, #f9fafb);
    border-bottom: 1px solid var(--border-color, #e5e7eb);
  }

  .card-header h2 {
    font-size: 1.125rem;
    font-weight: 600;
    color: var(--text-primary, #1f2937);
    margin: 0;
  }

  .card-content {
    padding: 1.5rem;
  }

  .description {
    color: var(--text-secondary, #6b7280);
    font-size: 0.875rem;
    line-height: 1.5;
    margin-bottom: 1rem;
  }

  .info-message {
    padding: 0.75rem 1rem;
    background-color: #f0f9ff;
    border: 1px solid #bae6fd;
    border-radius: 0.375rem;
    color: #075985;
    font-size: 0.875rem;
    line-height: 1.5;
  }

  .loading {
    display: flex;
    justify-content: center;
    padding: 1rem 0;
  }

  .status-badge {
    padding: 0.25rem 0.75rem;
    border-radius: 0.25rem;
    font-size: 0.875rem;
    font-weight: 500;
  }

  .status-badge.enabled {
    background-color: #dcfce7;
    color: #166534;
  }

  .status-badge.disabled {
    background-color: #fee2e2;
    color: #991b1b;
  }

  .mfa-actions {
    margin-top: 1rem;
    display: flex;
    gap: 0.5rem;
  }

  .action-button {
    padding: 0.5rem 1rem;
    border: none;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    font-weight: 500;
    cursor: pointer;
    transition: all 0.2s;
  }

  .action-button.primary {
    background-color: var(--primary-color, #3b82f6);
    color: white;
  }

  .action-button.primary:hover:not(:disabled) {
    background-color: var(--primary-hover, #2563eb);
  }

  .action-button.secondary {
    background-color: #f3f4f6;
    color: #374151;
  }

  .action-button.secondary:hover {
    background-color: #e5e7eb;
  }

  .action-button.danger {
    background-color: #ef4444;
    color: white;
  }

  .action-button.danger:hover {
    background-color: #dc2626;
  }

  @media (max-width: 640px) {
    .action-button.ui-btn-mobile-full {
      width: 100%;
      justify-content: center;
      box-sizing: border-box;
    }
  }

  /* モーダル */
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

  .warning {
    background: #fef3c7;
    border: 1px solid #fbbf24;
    border-radius: 0.375rem;
    padding: 1rem;
    margin-bottom: 1rem;
    color: #92400e;
  }

  .danger-warning {
    background: #fef2f2;
    border: 1px solid #fecaca;
    border-radius: 0.375rem;
    padding: 1rem;
    margin-bottom: 1rem;
    color: #991b1b;
  }

  .danger-warning strong {
    display: block;
    margin-bottom: 0.5rem;
    color: #dc2626;
  }

  .danger-warning ul {
    margin: 0.5rem 0;
    padding-left: 1.5rem;
  }

  .danger-warning li {
    margin: 0.25rem 0;
  }

  .error {
    color: #dc2626;
    font-size: 0.875rem;
    margin-top: 0.5rem;
  }

  .code-input {
    width: 200px;
    font-size: 1.5rem;
    text-align: center;
    letter-spacing: 0.5rem;
    padding: 0.75rem;
    border: 2px solid #e5e7eb;
    border-radius: 0.375rem;
    margin: 1rem auto;
    display: block;
  }

  .code-input:focus {
    outline: none;
    border-color: #3b82f6;
  }

  .button-group {
    display: flex;
    gap: 1rem;
    justify-content: flex-end;
    margin-top: 1.5rem;
  }

  .primary-button {
    padding: 0.5rem 1rem;
    background-color: #3b82f6;
    color: white;
    border: none;
    border-radius: 0.375rem;
    font-weight: 500;
    cursor: pointer;
    transition: background-color 0.2s;
  }

  .primary-button:hover:not(:disabled) {
    background-color: #2563eb;
  }

  .primary-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .secondary-button {
    padding: 0.5rem 1rem;
    background-color: white;
    color: #374151;
    border: 1px solid #d1d5db;
    border-radius: 0.375rem;
    font-weight: 500;
    cursor: pointer;
    transition: all 0.2s;
  }

  .secondary-button:hover {
    background-color: #f9fafb;
  }

  .danger-button {
    padding: 0.5rem 1rem;
    background-color: #dc2626;
    color: white;
    border: none;
    border-radius: 0.375rem;
    font-weight: 500;
    cursor: pointer;
    transition: background-color 0.2s;
  }

  .danger-button:hover:not(:disabled) {
    background-color: #b91c1c;
  }

  .danger-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .full-width {
    width: 100%;
  }
</style>
