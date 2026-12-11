<script>
  import { goto } from '$app/navigation'
  import { authService, user as authUser } from '$lib/auth'
  import { t, uiLocale } from '$lib/i18n.js'
  import AccountInfo from '$lib/components/security/AccountInfo.svelte'
  import AccountDeletion from '$lib/components/security/AccountDeletion.svelte'
  import PasswordSection from '$lib/components/security/PasswordSection.svelte'
  import MFASection from '$lib/components/security/MFASection.svelte'

  let loading = $state(true)

  $effect(() => {
    ;(async () => {
      const isAuthenticated = await authService.checkAuth()
      if (!isAuthenticated) {
        goto('/login')
        return
      }

      loading = false
    })()
  })
</script>

<svelte:head>
  <title>{t($uiLocale, 'account.title')} - TechDrill</title>
</svelte:head>

<div class="security-settings">
  <div class="header">
    <h1>{t($uiLocale, 'account.title')}</h1>
    <a href="/drill" class="back-link">← {t($uiLocale, 'account.backToDashboard')}</a>
  </div>

  {#if loading}
    <div class="loading">{t($uiLocale, 'common.loading')}</div>
  {:else if $authUser}
    <!-- アカウント情報セクション -->
    <AccountInfo user={$authUser} />

    <!-- パスワード変更セクション -->
    <PasswordSection user={$authUser} />

    <!-- 二段階認証セクション -->
    <MFASection user={$authUser} />

    <!-- アカウント削除セクション -->
    <AccountDeletion user={$authUser} />
  {/if}
</div>

<style>
  .security-settings {
    max-width: 800px;
    margin: 0 auto;
    padding: 2rem;
  }

  .header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 2rem;
  }

  .header h1 {
    font-size: 2rem;
    font-weight: 600;
    color: var(--text-primary, #1f2937);
    margin: 0;
  }

  .back-link {
    color: var(--primary-color, #3b82f6);
    text-decoration: none;
    font-size: 0.875rem;
    transition: opacity 0.2s;
  }

  .back-link:hover {
    opacity: 0.8;
  }

  .loading {
    display: flex;
    justify-content: center;
    padding: 4rem 0;
  }

  @media (max-width: 640px) {
    .security-settings {
      padding: 1rem;
    }

    .header {
      flex-direction: column;
      align-items: flex-start;
      gap: 0.5rem;
    }

    .back-link {
      align-self: flex-start;
    }
  }
</style>
