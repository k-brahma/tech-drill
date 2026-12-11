<script>
  import { goto } from '$app/navigation'
  import { t, uiLocale } from '$lib/i18n.js'
  import { apiFetch } from '$lib/api.js'

  let email = $state('')
  let error = $state('')
  let success = $state(false)
  let isLoading = $state(false)

  async function handleSubmit() {
    error = ''
    isLoading = true

    try {
      const response = await apiFetch('/auth/password-reset', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ email }),
      })

      const data = await response.json()

      if (response.ok) {
        success = true
      } else {
        error = data.detail || t($uiLocale, 'public.resetPasswordError')
      }
    } catch (err) {
      error = t($uiLocale, 'public.forgotPasswordError')
    } finally {
      isLoading = false
    }
  }
</script>

<svelte:head>
  <title>{t($uiLocale, 'public.forgotPasswordTitle')} - TechDrill</title>
</svelte:head>

<div class="reset-container">
  <div class="form-wrapper">
    <h2 class="page-title">{t($uiLocale, 'public.forgotPasswordHeading')}</h2>

    {#if success}
      <div class="success-message">
        <h3>{t($uiLocale, 'public.forgotPasswordSuccessTitle')}</h3>
        <p>
          {t($uiLocale, 'public.forgotPasswordSuccessMessage')}
        </p>
        <p>{t($uiLocale, 'public.forgotPasswordSuccessExpiry')}</p>
        <button onclick={() => goto('/login')} class="back-button">
          {t($uiLocale, 'public.forgotPasswordBackToLogin')}
        </button>
      </div>
    {:else}
      <p class="description">
        {t($uiLocale, 'public.forgotPasswordDescription')}
      </p>

      <form
        class="reset-form"
        onsubmit={(e) => {
          e.preventDefault()
          handleSubmit()
        }}
      >
        {#if error}
          <div class="error-message">
            <p>{error}</p>
          </div>
        {/if}

        <div>
          <label for="email" class="visually-hidden"
            >{t($uiLocale, 'public.forgotPasswordEmailLabel')}</label
          >
          <input
            id="email"
            type="email"
            required
            bind:value={email}
            class="form-input"
            placeholder={t($uiLocale, 'public.forgotPasswordEmailPlaceholder')}
            disabled={isLoading}
          />
        </div>

        <div class="button-group">
          <button
            type="button"
            onclick={() => goto('/login')}
            class="secondary-button"
            disabled={isLoading}
          >
            {t($uiLocale, 'public.forgotPasswordCancel')}
          </button>
          <button type="submit" class="submit-button" disabled={isLoading || !email}>
            {isLoading
              ? t($uiLocale, 'public.forgotPasswordSubmitting')
              : t($uiLocale, 'public.forgotPasswordSubmit')}
          </button>
        </div>
      </form>
    {/if}
  </div>
</div>

<style>
  .reset-container {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 3rem 1rem;
    background-color: #f9fafb;
  }

  .form-wrapper {
    max-width: 28rem;
    width: 100%;
    background-color: white;
    padding: 2rem;
    border-radius: 0.5rem;
    box-shadow:
      0 1px 3px 0 rgba(0, 0, 0, 0.1),
      0 1px 2px 0 rgba(0, 0, 0, 0.06);
  }

  .page-title {
    font-size: 1.875rem;
    font-weight: 800;
    color: #111827;
    text-align: center;
    margin: 0 0 1rem 0;
  }

  .description {
    text-align: center;
    color: #6b7280;
    font-size: 0.875rem;
    margin-bottom: 2rem;
  }

  .reset-form {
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

  .success-message {
    text-align: center;
    padding: 1rem 0;
  }

  .success-message h3 {
    color: #16a34a;
    font-size: 1.25rem;
    font-weight: 600;
    margin: 0 0 1rem 0;
  }

  .success-message p {
    color: #6b7280;
    font-size: 0.875rem;
    margin: 0.5rem 0;
    line-height: 1.5;
  }

  .visually-hidden {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: -1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    border-width: 0;
  }

  .form-input {
    appearance: none;
    display: block;
    width: 100%;
    padding: 0.75rem 1rem;
    border: 1px solid #d1d5db;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    background-color: white;
    transition:
      border-color 0.15s ease-in-out,
      box-shadow 0.15s ease-in-out;
  }

  .form-input:focus {
    outline: none;
    border-color: #4f46e5;
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1);
  }

  .form-input::placeholder {
    color: #9ca3af;
  }

  .form-input:disabled {
    background-color: #f3f4f6;
    cursor: not-allowed;
  }

  .button-group {
    display: flex;
    gap: 1rem;
  }

  .button-group button {
    flex: 1;
  }

  .submit-button {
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

  .back-button {
    margin-top: 2rem;
    padding: 0.75rem 2rem;
    border: none;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    font-weight: 500;
    color: white;
    background-color: #4f46e5;
    cursor: pointer;
    transition: background-color 0.15s ease-in-out;
  }

  .back-button:hover {
    background-color: #4338ca;
  }
</style>
