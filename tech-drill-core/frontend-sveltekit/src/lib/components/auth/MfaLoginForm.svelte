<script lang="ts">
  import { t, uiLocale } from '$lib/i18n.js'
  import MFACodeInput from '$lib/components/mfa/MFACodeInput.svelte'

  type Handler = () => void | Promise<void>
  type FormatHandler = (event: Event) => void

  let {
    mfaCode = $bindable(''),
    mfaError = '',
    useBackupCode = false,
    isLoading = false,
    onVerify,
    onCancel,
    onToggleBackupCode,
    onFormatBackupCode,
  } = $props<{
    mfaCode?: string
    mfaError?: string
    useBackupCode?: boolean
    isLoading?: boolean
    onVerify?: Handler
    onCancel?: Handler
    onToggleBackupCode?: Handler
    onFormatBackupCode?: FormatHandler
  }>()

  let backupCodeInput: HTMLInputElement | null = $state(null)

  $effect(() => {
    if (useBackupCode && backupCodeInput && !isLoading) {
      backupCodeInput.focus()
    }
  })
</script>

<div>
  <h2 class="page-title">{t($uiLocale, 'mfa.title')}</h2>
  <p class="toggle-mode-text">
    {useBackupCode ? t($uiLocale, 'mfa.backupPrompt') : t($uiLocale, 'mfa.appPrompt')}
  </p>
</div>

<form
  class="auth-form"
  onsubmit={(e) => {
    e.preventDefault()
    void onVerify?.()
  }}
>
  {#if mfaError}
    <div class="error-message">
      <p>{mfaError}</p>
    </div>
  {/if}

  {#if useBackupCode}
    <div class="backup-code-input-wrapper">
      <input
        bind:this={backupCodeInput}
        type="text"
        bind:value={mfaCode}
        oninput={onFormatBackupCode}
        placeholder="1234-5678"
        maxlength="9"
        class="backup-code-input"
        autocomplete="one-time-code"
        disabled={isLoading}
      />
      <div class="code-hint">{t($uiLocale, 'mfa.backupHint')}</div>
    </div>
  {:else}
    <MFACodeInput bind:value={mfaCode} disabled={isLoading} autofocus={true} />
  {/if}

  <div class="button-group">
    <button
      type="button"
      class="secondary-button"
      onclick={() => void onCancel?.()}
      disabled={isLoading}
    >
      {t($uiLocale, 'common.cancel')}
    </button>
    <button
      type="submit"
      class="submit-button"
      disabled={isLoading || (useBackupCode ? mfaCode.length !== 9 : mfaCode.length !== 6)}
    >
      {isLoading ? t($uiLocale, 'mfa.verifying') : t($uiLocale, 'common.confirm')}
    </button>
  </div>

  <p class="help-text">
    {#if useBackupCode}
      {t($uiLocale, 'mfa.useAppInstead')}
      <br />
      <button type="button" class="link-button" onclick={() => void onToggleBackupCode?.()}>
        {t($uiLocale, 'mfa.useAppCode')}
      </button>
    {:else}
      {t($uiLocale, 'mfa.cannotAccessApp')}
      <br />
      <button type="button" class="link-button" onclick={() => void onToggleBackupCode?.()}>
        {t($uiLocale, 'mfa.useBackupCode')}
      </button>
    {/if}
  </p>
</form>

<style>
  .page-title {
    font-size: 1.875rem;
    font-weight: 800;
    color: #111827;
    text-align: center;
    margin: 0;
  }

  .toggle-mode-text {
    margin-top: 0.5rem;
    text-align: center;
    font-size: 0.875rem;
    color: #6b7280;
  }

  .auth-form {
    margin-top: 2rem;
    display: flex;
    flex-direction: column;
    gap: 1.5rem;
  }

  .error-message {
    background-color: #fef2f2;
    border: 1px solid #fecaca;
    color: #dc2626;
    padding: 0.75rem 1rem;
    border-radius: 0.375rem;
    font-size: 0.875rem;
  }

  .error-message p {
    margin: 0;
  }

  .button-group {
    display: flex;
    gap: 1rem;
    margin-top: 1rem;
  }

  .button-group button {
    flex: 1;
  }

  .secondary-button {
    display: flex;
    justify-content: center;
    padding: 0.75rem 1rem;
    border: 1px solid #d1d5db;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    font-weight: 500;
    color: #374151;
    background-color: white;
    cursor: pointer;
    transition: all 0.15s ease-in-out;
  }

  .secondary-button:hover:not(:disabled) {
    background-color: #f9fafb;
  }

  .secondary-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .submit-button {
    width: 100%;
    display: flex;
    justify-content: center;
    padding: 0.75rem 1rem;
    border: none;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    font-weight: 500;
    color: white;
    background-color: #4f46e5;
    cursor: pointer;
    transition: background-color 0.15s ease-in-out;
  }

  .submit-button:hover:not(:disabled) {
    background-color: #4338ca;
  }

  .submit-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .help-text {
    margin-top: 1.5rem;
    font-size: 0.875rem;
    color: #6b7280;
    text-align: center;
    line-height: 1.5;
  }

  .link-button {
    background: none;
    border: none;
    color: #4f46e5;
    cursor: pointer;
    text-decoration: underline;
    font-size: 0.875rem;
  }

  .link-button:hover {
    color: #4338ca;
  }

  .backup-code-input-wrapper {
    text-align: center;
    margin: 1rem 0;
  }

  .backup-code-input {
    width: 200px;
    font-size: 1.25rem;
    text-align: center;
    letter-spacing: 0.25rem;
    padding: 0.75rem;
    border: 2px solid #e5e7eb;
    border-radius: 0.375rem;
    margin: 0 auto;
    display: block;
    font-family: monospace;
  }

  .backup-code-input:focus {
    outline: none;
    border-color: #3b82f6;
    box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1);
  }

  .backup-code-input:disabled {
    background-color: #f3f4f6;
    cursor: not-allowed;
  }

  .code-hint {
    font-size: 0.75rem;
    color: #6b7280;
    margin-top: 0.5rem;
  }
</style>
