<script>
  import api from '$lib/api'
  import { t, uiLocale } from '$lib/i18n.js'

  let { showForm = $bindable(false) } = $props()

  let passwordForm = $state({
    currentPassword: '',
    newPassword: '',
    confirmPassword: '',
  })
  let passwordError = $state('')
  let passwordSuccess = $state('')
  let isSubmitting = $state(false)

  async function handlePasswordChange() {
    passwordError = ''
    passwordSuccess = ''

    if (passwordForm.newPassword !== passwordForm.confirmPassword) {
      passwordError = t($uiLocale, 'security.passwordMismatch')
      return
    }

    if (passwordForm.newPassword.length < 8) {
      passwordError = t($uiLocale, 'security.passwordTooShort')
      return
    }

    isSubmitting = true

    try {
      const response = await api.post('/auth/password-change', {
        current_password: passwordForm.currentPassword,
        new_password: passwordForm.newPassword,
      })

      passwordSuccess = t($uiLocale, 'security.passwordChanged')
      passwordForm = {
        currentPassword: '',
        newPassword: '',
        confirmPassword: '',
      }

      setTimeout(() => {
        passwordSuccess = ''
        showForm = false
      }, 3000)
    } catch (error) {
      console.error('Password change error:', error)

      // APIからのエラーメッセージを詳しく取得
      if (error.response?.data?.detail) {
        passwordError = error.response.data.detail
      } else if (error.response?.data?.error) {
        passwordError = error.response.data.error
      } else if (error.response?.data?.message) {
        passwordError = error.response.data.message
      } else if (error.response?.status === 400) {
        passwordError = t($uiLocale, 'security.currentPasswordIncorrect')
      } else if (error.response?.status === 401) {
        passwordError = t($uiLocale, 'security.authRetry')
      } else if (error.message) {
        passwordError = `エラー: ${error.message}`
      } else {
        passwordError = t($uiLocale, 'security.passwordChangeFailed')
      }
    } finally {
      isSubmitting = false
    }
  }

  function resetForm() {
    passwordForm = {
      currentPassword: '',
      newPassword: '',
      confirmPassword: '',
    }
    passwordError = ''
    passwordSuccess = ''
  }

  $effect(() => {
    if (!showForm) {
      resetForm()
    }
  })
</script>

{#if showForm}
  <form
    onsubmit={(e) => {
      e.preventDefault()
      handlePasswordChange()
    }}
    class="password-form"
  >
    <div class="form-group">
      <label for="currentPassword">{t($uiLocale, 'security.currentPassword')}</label>
      <input
        type="password"
        id="currentPassword"
        bind:value={passwordForm.currentPassword}
        required
        disabled={isSubmitting}
      />
    </div>

    <div class="form-group">
      <label for="newPassword">{t($uiLocale, 'security.newPassword')}</label>
      <input
        type="password"
        id="newPassword"
        bind:value={passwordForm.newPassword}
        required
        minlength="8"
        disabled={isSubmitting}
      />
      <p class="hint">{t($uiLocale, 'security.passwordHint')}</p>
    </div>

    <div class="form-group">
      <label for="confirmPassword">{t($uiLocale, 'security.confirmPassword')}</label>
      <input
        type="password"
        id="confirmPassword"
        bind:value={passwordForm.confirmPassword}
        required
        disabled={isSubmitting}
      />
    </div>

    {#if passwordError}
      <div class="error-message">{passwordError}</div>
    {/if}

    {#if passwordSuccess}
      <div class="success-message">{passwordSuccess}</div>
    {/if}

    <button type="submit" class="submit-button" disabled={isSubmitting}>
      {isSubmitting
        ? t($uiLocale, 'security.passwordChanging')
        : t($uiLocale, 'security.changePassword')}
    </button>
  </form>
{/if}

<style>
  .password-form {
    margin-top: 1.5rem;
    max-width: 400px;
  }

  .form-group {
    margin-bottom: 1.25rem;
  }

  .form-group label {
    display: block;
    margin-bottom: 0.5rem;
    font-size: 0.875rem;
    font-weight: 500;
    color: var(--text-primary, #1f2937);
  }

  .form-group input {
    width: 100%;
    padding: 0.625rem 0.875rem;
    border: 1px solid var(--border-color, #e5e7eb);
    border-radius: 0.375rem;
    font-size: 0.875rem;
    transition: all 0.2s;
    background-color: var(--input-bg, #ffffff);
  }

  .form-group input:focus {
    outline: none;
    border-color: var(--primary-color, #3b82f6);
    box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1);
  }

  .form-group input:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .hint {
    margin-top: 0.25rem;
    font-size: 0.75rem;
    color: var(--text-secondary, #6b7280);
  }

  .error-message {
    background-color: #fee;
    border: 1px solid #fcc;
    color: #c00;
    padding: 0.75rem;
    border-radius: 0.375rem;
    margin-bottom: 1rem;
    font-size: 0.875rem;
  }

  .success-message {
    background-color: #efe;
    border: 1px solid #cfc;
    color: #060;
    padding: 0.75rem;
    border-radius: 0.375rem;
    margin-bottom: 1rem;
    font-size: 0.875rem;
  }

  .submit-button {
    width: 100%;
    padding: 0.625rem 1rem;
    background-color: var(--primary-color, #3b82f6);
    color: white;
    border: none;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    font-weight: 500;
    cursor: pointer;
    transition: background-color 0.2s;
  }

  .submit-button:hover:not(:disabled) {
    background-color: var(--primary-hover, #2563eb);
  }

  .submit-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
</style>
