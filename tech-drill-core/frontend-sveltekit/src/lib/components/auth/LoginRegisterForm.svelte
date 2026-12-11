<script lang="ts">
  import { t, uiLocale } from '$lib/i18n.js'

  type SubmitHandler = () => void | Promise<void>

  let {
    email = $bindable(''),
    password = $bindable(''),
    error = '',
    statusMessage = '',
    isLoading = false,
    onSubmit,
  } = $props<{
    email?: string
    password?: string
    error?: string
    statusMessage?: string
    isLoading?: boolean
    onSubmit?: SubmitHandler
  }>()
</script>

<div>
  <h2 class="page-title">{t($uiLocale, 'auth.loginTitle')}</h2>
</div>

<form
  class="auth-form"
  onsubmit={(e) => {
    e.preventDefault()
    void onSubmit?.()
  }}
>
  {#if error}
    <div class="error-message">
      <p>{error}</p>
    </div>
  {/if}

  {#if statusMessage}
    <div class="notice-message">
      <p>{statusMessage}</p>
    </div>
  {/if}

  <div class="input-group">
    <div>
      <label for="email-address" class="visually-hidden">{t($uiLocale, 'auth.email')}</label>
      <input
        id="email-address"
        name="email"
        type="email"
        autocomplete="email"
        required
        bind:value={email}
        class="form-input input-top"
        placeholder={t($uiLocale, 'auth.email')}
      />
    </div>

    <div>
      <label for="password" class="visually-hidden">{t($uiLocale, 'auth.password')}</label>
      <input
        id="password"
        name="password"
        type="password"
        autocomplete="current-password"
        required
        bind:value={password}
        class="form-input input-bottom"
        placeholder={t($uiLocale, 'auth.password')}
      />
    </div>
  </div>

  <div class="forgot-password">
    <a href="/forgot-password" class="forgot-password-link">
      {t($uiLocale, 'auth.forgotPassword')}
    </a>
  </div>

  <div>
    <button type="submit" disabled={isLoading} class="submit-button">
      {isLoading ? t($uiLocale, 'common.processing') : t($uiLocale, 'auth.submitLogin')}
    </button>
  </div>

  <!-- Google ログインボタンは現在停止中。OAuth 実装自体は再開用に保持する。 -->

  <div class="terms-notice">
    <p>
      {t($uiLocale, 'auth.termsNoticePrefix')}
      <a href="/terms" target="_blank" class="terms-notice-link">{t($uiLocale, 'auth.terms')}</a>
      {t($uiLocale, 'auth.termsNoticeJoin')}
      <a href="/privacy" target="_blank" class="terms-notice-link">{t($uiLocale, 'auth.privacy')}</a
      >
      {t($uiLocale, 'auth.termsNoticeSuffix')}
    </p>
  </div>

  <div class="help-section">
    <p>
      {t($uiLocale, 'auth.help')}
      <a href="/contact" class="help-link">{t($uiLocale, 'auth.contact')}</a>
    </p>
  </div>
</form>

<style>
  .page-title {
    font-size: 1.875rem;
    font-weight: 800;
    color: #111827;
    text-align: center;
    margin: 0;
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

  .notice-message {
    background-color: #eff6ff;
    border: 1px solid #bfdbfe;
    color: #1d4ed8;
    padding: 0.75rem 1rem;
    border-radius: 0.375rem;
    font-size: 0.875rem;
  }

  .notice-message p {
    margin: 0;
  }

  .input-group {
    border-radius: 0.375rem;
    box-shadow: 0 1px 2px 0 rgba(0, 0, 0, 0.05);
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
    position: relative;
    display: block;
    width: 100%;
    padding: 0.75rem 1rem;
    border: 1px solid #d1d5db;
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

  .input-top {
    border-bottom: 0;
    border-radius: 0.375rem 0.375rem 0 0;
  }

  .input-bottom {
    border-radius: 0 0 0.375rem 0.375rem;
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

  .forgot-password {
    text-align: center;
    margin-top: -0.5rem;
  }

  .forgot-password-link {
    color: #4f46e5;
    font-size: 0.875rem;
    text-decoration: none;
    font-weight: 500;
    transition: color 0.15s ease-in-out;
  }

  .forgot-password-link:hover {
    color: #4338ca;
    text-decoration: underline;
  }

  .terms-notice {
    margin-top: 1.5rem;
    text-align: center;
  }

  .terms-notice p {
    font-size: 0.75rem;
    color: #6b7280;
    line-height: 1.5;
    margin: 0;
  }

  .terms-notice-link {
    color: #4f46e5;
    text-decoration: underline;
    font-weight: 500;
    transition: color 0.15s ease-in-out;
  }

  .terms-notice-link:hover {
    color: #4338ca;
  }

  .help-section {
    margin-top: 1rem;
    padding-top: 1rem;
    border-top: 1px solid #e5e7eb;
    text-align: center;
  }

  .help-section p {
    font-size: 0.875rem;
    color: #6b7280;
    margin: 0;
  }

  .help-link {
    color: #4f46e5;
    text-decoration: underline;
    font-weight: 500;
    transition: color 0.15s ease-in-out;
  }

  .help-link:hover {
    color: #4338ca;
  }
</style>
