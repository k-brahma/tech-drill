<script>
  import { page } from '$app/state'
  import { goto } from '$app/navigation'
  import api from '$lib/api'
  import { t, uiLocale } from '$lib/i18n.js'

  let verifying = $state(true)
  let message = $state('')
  let error = $state(false)

  $effect(() => {
    ;(async () => {
      const token = page.params.token

      if (!token) {
        message = t($uiLocale, 'public.verifyEmailInvalidLink')
        error = true
        verifying = false
        return
      }

      try {
        const response = await api.post(`/auth/verify-email/${token}`)
        message = response.data.message || t($uiLocale, 'public.verifyEmailSuccess')
        error = false

        // Redirect to login after 3 seconds
        setTimeout(() => {
          goto('/login?verified=true')
        }, 3000)
      } catch (err) {
        const apiError = /** @type {any} */ (err)
        error = true
        if (apiError.response?.status === 400) {
          message =
            apiError.response.data.detail || t($uiLocale, 'public.verifyEmailInvalidOrExpired')
        } else {
          message =
            apiError.response?.data?.detail ||
            apiError.response?.data?.message ||
            t($uiLocale, 'public.verifyEmailError')
        }
      } finally {
        verifying = false
      }
    })()
  })
</script>

<svelte:head>
  <title>{t($uiLocale, 'public.verifyEmailTitle')} - TechDrill</title>
</svelte:head>

<div class="verify-container">
  <div class="verify-card">
    <h1>{t($uiLocale, 'public.verifyEmailHeading')}</h1>

    {#if verifying}
      <div class="loading">
        <div class="spinner"></div>
        <p>{t($uiLocale, 'public.verifyEmailChecking')}</p>
      </div>
    {:else}
      <div class="message {error ? 'error' : 'success'}">
        <p>{message}</p>
        {#if !error}
          <p class="redirect">{t($uiLocale, 'public.verifyEmailRedirecting')}</p>
        {:else}
          <a href="/login" class="btn">{t($uiLocale, 'public.resetPasswordBackToLogin')}</a>
        {/if}
      </div>
    {/if}
  </div>
</div>

<style>
  .verify-container {
    min-height: 100vh;
    display: flex;
    justify-content: center;
    align-items: center;
    padding: 20px;
    background-color: #f5f5f5;
  }

  .verify-card {
    background: white;
    padding: 40px;
    border-radius: 8px;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
    max-width: 400px;
    width: 100%;
    text-align: center;
  }

  h1 {
    margin-bottom: 30px;
    color: #333;
  }

  .loading {
    padding: 20px;
  }

  .spinner {
    width: 40px;
    height: 40px;
    margin: 0 auto 20px;
    border: 4px solid #f3f3f3;
    border-top: 4px solid #3498db;
    border-radius: 50%;
    animation: spin 1s linear infinite;
  }

  @keyframes spin {
    0% {
      transform: rotate(0deg);
    }
    100% {
      transform: rotate(360deg);
    }
  }

  .message {
    padding: 20px;
    border-radius: 4px;
    margin-bottom: 20px;
  }

  .message.success {
    background-color: #d4edda;
    color: #155724;
  }

  .message.error {
    background-color: #f8d7da;
    color: #721c24;
  }

  .redirect {
    margin-top: 10px;
    font-size: 0.9em;
    color: #666;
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
</style>
