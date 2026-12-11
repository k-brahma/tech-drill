<script>
  import api from '$lib/api'
  import { getErrorMessage } from '$lib/errorHandler'
  import { t, uiLocale } from '$lib/i18n.js'

  let { user } = $props()

  let confirmationEmail = $state('')
  let requesting = $state(false)
  let requested = $state(false)
  let error = $state('')

  const canRequest = $derived(
    confirmationEmail.trim().toLowerCase() === (user.email || '').toLowerCase() && !requesting
  )

  async function requestDeletion() {
    if (!canRequest) return

    error = ''
    requesting = true

    try {
      await api.post('/auth/me/delete-request', {
        confirmation_email: confirmationEmail.trim(),
      })
      requested = true
    } catch (err) {
      error = getErrorMessage(err)
    } finally {
      requesting = false
    }
  }
</script>

<div class="security-card danger-card">
  <div class="card-header">
    <h2>{t($uiLocale, 'account.deleteAccountTitle')}</h2>
  </div>

  <div class="card-content">
    {#if requested}
      <p class="danger-description">{t($uiLocale, 'account.deleteEmailSentDescription')}</p>
      <p class="help-text">{t($uiLocale, 'account.deleteEmailSentHelp')}</p>
    {:else}
      <p class="danger-description">{t($uiLocale, 'account.deleteAccountDescription')}</p>
      <p class="danger-warning">{t($uiLocale, 'account.deleteAccountWarning')}</p>

      {#if error}
        <div class="error-message">{error}</div>
      {/if}

      <div class="form-group">
        <label for="delete-confirm-email">{t($uiLocale, 'account.deleteConfirmEmailLabel')}</label>
        <input
          id="delete-confirm-email"
          type="email"
          class="form-input"
          bind:value={confirmationEmail}
          placeholder={user.email}
          autocomplete="off"
          disabled={requesting}
        />
        <p class="help-text">
          {t($uiLocale, 'account.deleteConfirmEmailHelp', { email: user.email })}
        </p>
      </div>

      <button
        class="delete-account-button"
        type="button"
        onclick={requestDeletion}
        disabled={!canRequest}
      >
        {requesting
          ? t($uiLocale, 'account.sendingDeleteEmail')
          : t($uiLocale, 'account.sendDeleteEmail')}
      </button>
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

  .danger-card {
    border-color: #fecaca;
  }

  .card-header {
    padding: 1.25rem 1.5rem;
    background-color: #fef2f2;
    border-bottom: 1px solid #fecaca;
  }

  .card-header h2 {
    font-size: 1.125rem;
    font-weight: 600;
    color: #991b1b;
    margin: 0;
  }

  .card-content {
    padding: 1.5rem;
  }

  .danger-description {
    margin: 0 0 0.75rem;
    color: var(--text-primary, #1f2937);
    font-size: 0.875rem;
    line-height: 1.6;
  }

  .danger-warning {
    margin: 0 0 1.25rem;
    color: #991b1b;
    font-size: 0.875rem;
    font-weight: 600;
    line-height: 1.6;
  }

  .form-group {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    margin-bottom: 1rem;
  }

  .form-group label {
    font-weight: 500;
    color: var(--text-primary, #1f2937);
    font-size: 0.875rem;
  }

  .form-input {
    padding: 0.5rem 0.75rem;
    font-size: 0.875rem;
    border: 1px solid var(--border-color, #e5e7eb);
    border-radius: 0.375rem;
    transition: border-color 0.2s;
  }

  .form-input:focus {
    outline: none;
    border-color: #dc2626;
    box-shadow: 0 0 0 3px rgba(220, 38, 38, 0.1);
  }

  .help-text {
    font-size: 0.75rem;
    color: var(--text-secondary, #6b7280);
    margin: 0;
    line-height: 1.5;
  }

  .delete-account-button {
    padding: 0.625rem 1rem;
    font-size: 0.875rem;
    border: none;
    border-radius: 0.375rem;
    background-color: #dc2626;
    color: white;
    cursor: pointer;
    transition: background-color 0.2s;
  }

  .delete-account-button:hover:not(:disabled) {
    background-color: #b91c1c;
  }

  .delete-account-button:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .error-message {
    padding: 0.75rem 1rem;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    margin-bottom: 1rem;
    background-color: #fee;
    color: #dc2626;
    border: 1px solid #fecaca;
  }

  @media (max-width: 640px) {
    .delete-account-button {
      width: 100%;
    }
  }
</style>
