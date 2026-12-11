<script lang="ts">
  import { authService } from '$lib/auth.js'
  import { consumeAccountDeletedNotice } from '$lib/auth-notices.js'
  import { createHttpError, getAuthErrorMessage, parseApiResponseData } from '$lib/auth-error.js'
  import { apiFetch } from '$lib/api.js'
  import { goto } from '$app/navigation'
  import { page } from '$app/state'
  import { t, uiLocale } from '$lib/i18n.js'
  import { onMount } from 'svelte'
  import LoginRegisterForm from '$lib/components/auth/LoginRegisterForm.svelte'
  import MfaLoginForm from '$lib/components/auth/MfaLoginForm.svelte'

  // ログイン後の戻り先。`next` を現在の origin で解決し、same-origin のときだけ採用する。
  // 文字列前方一致ではなく URL.origin 比較にすることで、`/\evil.com` のような
  // バックスラッシュ系を含む open-redirect バイパスも防ぐ。
  function resolveNextPath(): string {
    const next = page.url.searchParams.get('next')
    if (next) {
      try {
        const resolved = new URL(next, window.location.origin)
        if (resolved.origin === window.location.origin) {
          return resolved.pathname + resolved.search + resolved.hash
        }
      } catch {
        // 不正な next は無視してドリル画面へ
      }
    }
    return '/drill'
  }

  // ログイン済みユーザーの自動リダイレクト
  $effect(() => {
    ;(async () => {
      const isLoggedIn = await authService.checkAuth()
      if (isLoggedIn) {
        goto(resolveNextPath())
      }
    })()
  })

  // フォームの状態管理用の変数
  let email = $state('')
  let password = $state('')
  let error = $state('')
  let isLoading = $state(false)
  let accountDeleted = $state(false)

  onMount(() => {
    accountDeleted = consumeAccountDeletedNotice()
  })

  // MFA関連の状態
  let showMfaForm = $state(false)
  let tempToken = $state('')
  let mfaCode = $state('')
  let mfaError = $state('')
  let useBackupCode = $state(false)

  async function handleSubmit() {
    error = ''

    isLoading = true

    try {
      const response = await apiFetch('/auth/login', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ email, password }),
      })

      const data = await parseApiResponseData(response)

      if (response.status === 202) {
        tempToken = data.temp_token
        showMfaForm = true
        mfaError = ''
        mfaCode = ''
      } else if (response.ok) {
        await handleLoginSuccess(data)
      } else {
        error = getAuthErrorMessage($uiLocale, createHttpError(response.status, data), 'login')
      }
    } catch (err: any) {
      error = getAuthErrorMessage($uiLocale, err, 'login')
    } finally {
      isLoading = false
    }
  }

  async function handleMfaVerify() {
    mfaError = ''

    if (useBackupCode) {
      const backupCodePattern = /^\d{4}-\d{4}$/
      if (!backupCodePattern.test(mfaCode)) {
        mfaError = 'バックアップコードの形式が正しくありません（例: 1234-5678）'
        return
      }
    }

    isLoading = true

    try {
      const response = await apiFetch('/auth/mfa-login', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          temp_token: tempToken,
          code: mfaCode,
        }),
      })

      const data = await parseApiResponseData(response)

      if (response.ok) {
        await handleLoginSuccess(data)
      } else {
        mfaError = getAuthErrorMessage($uiLocale, createHttpError(response.status, data), 'mfa')
      }
    } catch (apiError: any) {
      mfaError = getAuthErrorMessage($uiLocale, apiError, 'mfa')
    } finally {
      isLoading = false
    }
  }

  async function handleLoginSuccess(data: any) {
    await authService.finalizeAuthentication(data)
    goto(resolveNextPath())
  }

  function resetMfaForm() {
    showMfaForm = false
    tempToken = ''
    mfaCode = ''
    mfaError = ''
    password = ''
    useBackupCode = false
  }

  function toggleBackupCodeMode() {
    useBackupCode = !useBackupCode
    mfaCode = ''
    mfaError = ''
  }

  function formatBackupCode(event: Event) {
    const input = event.target as HTMLInputElement
    let value = input.value.replace(/[^0-9]/g, '')

    if (value.length > 4) {
      value = value.slice(0, 4) + '-' + value.slice(4, 8)
    }

    mfaCode = value
  }

  // Google ログイン UI は現在停止中。再開時は OAuthService の呼び出しをここへ戻す。
</script>

<svelte:head>
  <title>{t($uiLocale, 'auth.loginTitle')} - TechDrill</title>
</svelte:head>

<div class="login-container">
  <div class="form-wrapper">
    {#if showMfaForm}
      <MfaLoginForm
        bind:mfaCode
        {mfaError}
        {useBackupCode}
        {isLoading}
        onVerify={handleMfaVerify}
        onCancel={resetMfaForm}
        onToggleBackupCode={toggleBackupCodeMode}
        onFormatBackupCode={formatBackupCode}
      />
    {:else}
      <LoginRegisterForm
        bind:email
        bind:password
        {error}
        statusMessage={accountDeleted ? t($uiLocale, 'auth.accountDeleted') : ''}
        {isLoading}
        onSubmit={handleSubmit}
      />
    {/if}
  </div>
</div>

<style>
  .login-container {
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
</style>
