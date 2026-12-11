<script>
  import PasswordChangeForm from './PasswordChangeForm.svelte'
  import { t, uiLocale } from '$lib/i18n.js'

  let { user } = $props()

  let showPasswordForm = $state(false)

  function togglePasswordForm() {
    showPasswordForm = !showPasswordForm
  }
</script>

<div class="security-card">
  <div class="card-header">
    <h2>{t($uiLocale, 'security.password')}</h2>
    {#if user.oauth_provider}
      <span class="oauth-badge"
        >{t($uiLocale, 'security.signedInWithProvider', { provider: user.oauth_provider })}</span
      >
    {/if}
  </div>

  <div class="card-content">
    {#if user.oauth_provider}
      <p class="info-message">
        {t($uiLocale, 'security.providerPasswordInfo', { provider: user.oauth_provider })}
      </p>
    {:else}
      <p class="description">
        {t($uiLocale, 'security.passwordDescription')}
      </p>
      <button
        class="action-button primary ui-btn-mobile-full"
        onclick={togglePasswordForm}
        disabled={user.oauth_provider}
      >
        {showPasswordForm ? t($uiLocale, 'common.cancel') : t($uiLocale, 'security.changePassword')}
      </button>

      <PasswordChangeForm bind:showForm={showPasswordForm} />
    {/if}
  </div>
</div>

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

  .oauth-badge {
    padding: 0.25rem 0.75rem;
    background-color: #e0f2fe;
    color: #0369a1;
    border-radius: 0.375rem;
    font-size: 0.75rem;
    font-weight: 500;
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

  .action-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  @media (max-width: 640px) {
    .action-button.ui-btn-mobile-full {
      width: 100%;
      justify-content: center;
      box-sizing: border-box;
    }
  }
</style>
