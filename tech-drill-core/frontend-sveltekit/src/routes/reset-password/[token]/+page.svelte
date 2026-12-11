<script>
  import { page } from '$app/state'
  import { goto } from '$app/navigation'
  import api from '$lib/api'
  import { t, uiLocale } from '$lib/i18n.js'

  let token = $state('')
  let newPassword = $state('')
  let confirmPassword = $state('')
  let message = $state('')
  let error = $state(false)
  let loading = $state(false)
  let tokenValid = $state(true)

  $effect(() => {
    token = page.params.token || ''
    if (!token) {
      tokenValid = false
      message = t($uiLocale, 'public.resetPasswordInvalidLink')
      error = true
    }
  })

  async function handleSubmit(e) {
    e.preventDefault()

    if (newPassword !== confirmPassword) {
      message = t($uiLocale, 'public.resetPasswordMismatch')
      error = true
      return
    }

    if (newPassword.length < 8) {
      message = t($uiLocale, 'public.resetPasswordTooShort')
      error = true
      return
    }

    loading = true
    error = false
    message = ''

    try {
      await api.post('/auth/password-reset-confirm', {
        token,
        new_password: newPassword,
      })

      message = t($uiLocale, 'public.resetPasswordSuccess')
      error = false

      // Redirect to login after 2 seconds
      setTimeout(() => {
        goto('/login?reset=true')
      }, 2000)
    } catch (err) {
      error = true
      if (err.response?.status === 400) {
        message = err.response.data.detail || t($uiLocale, 'public.resetPasswordInvalidOrExpired')
      } else {
        message =
          err.response?.data?.detail ||
          err.response?.data?.message ||
          t($uiLocale, 'public.resetPasswordError')
      }
    } finally {
      loading = false
    }
  }
</script>

<svelte:head>
  <title>{t($uiLocale, 'public.resetPasswordTitle')} - TechDrill</title>
</svelte:head>

<div class="reset-container">
  <div class="reset-card">
    <h1>{t($uiLocale, 'public.resetPasswordHeading')}</h1>

    {#if !tokenValid}
      <div class="message error">
        <p>{message}</p>
        <a href="/login" class="btn">{t($uiLocale, 'public.resetPasswordBackToLogin')}</a>
      </div>
    {:else}
      <form
        onsubmit={(e) => {
          e.preventDefault()
          handleSubmit(e)
        }}
      >
        <div class="form-group">
          <label for="newPassword">{t($uiLocale, 'public.resetPasswordNewPassword')}</label>
          <input
            type="password"
            id="newPassword"
            bind:value={newPassword}
            required
            minlength="8"
            placeholder={t($uiLocale, 'public.resetPasswordNewPasswordPlaceholder')}
            disabled={loading}
          />
        </div>

        <div class="form-group">
          <label for="confirmPassword">{t($uiLocale, 'public.resetPasswordConfirmPassword')}</label>
          <input
            type="password"
            id="confirmPassword"
            bind:value={confirmPassword}
            required
            minlength="8"
            placeholder={t($uiLocale, 'public.resetPasswordConfirmPasswordPlaceholder')}
            disabled={loading}
          />
        </div>

        {#if message}
          <div class="message {error ? 'error' : 'success'}">
            <p>{message}</p>
          </div>
        {/if}

        <button type="submit" class="btn-submit" disabled={loading}>
          {loading
            ? t($uiLocale, 'public.resetPasswordSubmitting')
            : t($uiLocale, 'public.resetPasswordSubmit')}
        </button>
      </form>

      <div class="links">
        <a href="/login">{t($uiLocale, 'public.resetPasswordBackToLogin')}</a>
      </div>
    {/if}
  </div>
</div>

<style>
  .reset-container {
    min-height: 100vh;
    display: flex;
    justify-content: center;
    align-items: center;
    padding: 20px;
    background-color: #f5f5f5;
  }

  .reset-card {
    background: white;
    padding: 40px;
    border-radius: 8px;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
    max-width: 400px;
    width: 100%;
  }

  h1 {
    margin-bottom: 30px;
    color: #333;
    text-align: center;
  }

  .form-group {
    margin-bottom: 20px;
  }

  label {
    display: block;
    margin-bottom: 5px;
    color: #555;
    font-weight: 500;
  }

  input {
    width: 100%;
    padding: 10px;
    border: 1px solid #ddd;
    border-radius: 4px;
    font-size: 16px;
    transition: border-color 0.3s;
  }

  input:focus {
    outline: none;
    border-color: #007bff;
  }

  input:disabled {
    background-color: #f5f5f5;
    cursor: not-allowed;
  }

  .message {
    padding: 10px;
    border-radius: 4px;
    margin-bottom: 20px;
    text-align: center;
  }

  .message.success {
    background-color: #d4edda;
    color: #155724;
  }

  .message.error {
    background-color: #f8d7da;
    color: #721c24;
  }

  .btn-submit {
    width: 100%;
    padding: 12px;
    background-color: #007bff;
    color: white;
    border: none;
    border-radius: 4px;
    font-size: 16px;
    font-weight: 500;
    cursor: pointer;
    transition: background-color 0.3s;
  }

  .btn-submit:hover:not(:disabled) {
    background-color: #0056b3;
  }

  .btn-submit:disabled {
    background-color: #6c757d;
    cursor: not-allowed;
  }

  .btn {
    display: inline-block;
    padding: 10px 20px;
    background-color: #007bff;
    color: white;
    text-decoration: none;
    border-radius: 4px;
    margin-top: 10px;
    transition: background-color 0.3s;
  }

  .btn:hover {
    background-color: #0056b3;
  }

  .links {
    text-align: center;
    margin-top: 20px;
  }

  .links a {
    color: #007bff;
    text-decoration: none;
  }

  .links a:hover {
    text-decoration: underline;
  }
</style>
