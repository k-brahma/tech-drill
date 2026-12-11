<script lang="ts">
  import { OAuthService } from '$lib/oauth.js'
  import { t, uiLocale } from '$lib/i18n.js'

  let loading = $state(true)
  let errorKey = $state('')

  $effect(() => {
    ;(async () => {
      const result = await OAuthService.completeGoogleLogin(
        new URLSearchParams(window.location.search),
        '/drill'
      )

      if (!result.ok) {
        errorKey = result.errorKey || 'auth.googleCompleteFailed'
        loading = false
      }
    })()
  })
</script>

<svelte:head>
  <title>{t($uiLocale, 'auth.googleCallbackTitle')} - TechDrill</title>
</svelte:head>

<div class="callback-container">
  <div class="callback-wrapper">
    <div class="callback-card">
      {#if loading}
        <div class="loading-state">
          <div class="spinner"></div>
          <p class="loading-message">{t($uiLocale, 'auth.googleCallbackLoading')}</p>
        </div>
      {:else if errorKey}
        <div class="error-state">
          <h2 class="error-title">{t($uiLocale, 'auth.googleCallbackFailed')}</h2>
          <p class="error-message">{t($uiLocale, errorKey)}</p>
          <a href="/login" class="back-link">{t($uiLocale, 'auth.googleCallbackBackToLogin')}</a>
        </div>
      {/if}
    </div>
  </div>
</div>

<style>
  .callback-container {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    background-color: #f9fafb;
  }

  .callback-wrapper {
    max-width: 28rem;
    width: 100%;
    padding: 2rem 0;
  }

  .callback-card {
    background-color: white;
    box-shadow:
      0 10px 15px -3px rgba(0, 0, 0, 0.1),
      0 4px 6px -2px rgba(0, 0, 0, 0.05);
    border-radius: 0.5rem;
    padding: 2rem;
  }

  .loading-state {
    text-align: center;
  }

  .spinner {
    display: inline-block;
    width: 3rem;
    height: 3rem;
    border: 2px solid #e5e7eb;
    border-bottom-color: #4f46e5;
    border-radius: 50%;
    animation: spin 1s linear infinite;
  }

  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }

  .loading-message {
    margin-top: 1rem;
    color: #6b7280;
    margin-bottom: 0;
  }

  .error-state {
    text-align: center;
  }

  .error-title {
    font-size: 1.25rem;
    font-weight: 600;
    color: #dc2626;
    margin-bottom: 1rem;
    margin-top: 0;
  }

  .error-message {
    color: #374151;
    margin-bottom: 1.5rem;
    margin-top: 0;
  }

  .back-link {
    color: #4f46e5;
    text-decoration: none;
    transition: color 0.15s ease-in-out;
  }

  .back-link:hover {
    color: #6366f1;
  }
</style>
