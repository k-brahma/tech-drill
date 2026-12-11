<script lang="ts">
  import '../app.css'
  import { page } from '$app/state'
  import { authService, isAuthenticated } from '$lib/auth.js'
  import { installCapacitorAuthListener } from '$lib/capacitor-auth.js'
  import { t, uiLocale } from '$lib/i18n.js'
  import { isCapacitorApp } from '$lib/platform.js'
  import { goto } from '$app/navigation'
  import { onMount } from 'svelte'
  import type { Snippet } from 'svelte'
  import { creditPurchaseDialog } from '$lib/stores/creditPurchaseDialog.js'

  let { children }: { children: Snippet } = $props()

  let loading = $state(true)
  let showUserMenu = $state(false)
  let showMobileMenu = $state(false)
  // 402 で開く購入ダイアログは初回表示に不要なので、開くときに読み込む
  let CreditPurchaseDialog = $state<any>(null)
  const isNativeApp = isCapacitorApp()
  // トップページ（非ログインLP）は OGP/SEO のため、認証初期化を待たず
  // SSR の初期HTMLから本文と <svelte:head> を描画する（JS非実行クローラー対策）。
  // Capacitor アプリではクローラー対策が不要なため従来どおりスピナーで待つ
  // （ログイン済みユーザーの起動時に LP が一瞬見えるのを避ける）
  const isLandingPath = $derived(page.url.pathname === '/' && !isNativeApp)

  onMount(() => {
    let cleanup = () => {}

    void (async () => {
      await authService.checkAuth()
      loading = false
    })()

    void installCapacitorAuthListener({
      onSuccess: async () => {
        await goto('/drill')
      },
      onError: (message) => {
        console.error('Capacitor auth callback failed:', message)
      },
    }).then((removeListener) => {
      cleanup = removeListener
    })

    function handleAccountDeleted(event: Event) {
      event.preventDefault()
      void goto('/login')
    }

    window.addEventListener('tech-drill:account-deleted', handleAccountDeleted)

    return () => {
      cleanup()
      window.removeEventListener('tech-drill:account-deleted', handleAccountDeleted)
    }
  })

  $effect(() => {
    if (!$creditPurchaseDialog.open || CreditPurchaseDialog) return
    void import('$lib/components/billing/CreditPurchaseDialog.svelte').then((module) => {
      CreditPurchaseDialog = module.default
    })
  })

  function isPublicPath(pathname: string) {
    const exactPaths = ['/', '/login', '/forgot-password', '/terms', '/privacy', '/tokutei']
    const prefixPaths = [
      '/auth/google/callback',
      '/account/delete/confirm/',
      '/verify-email/',
      '/reset-password/',
    ]

    if (exactPaths.includes(pathname)) {
      return true
    }

    return prefixPaths.some((path) => pathname.startsWith(path))
  }

  // 認証状態に応じた route guard
  $effect(() => {
    if (loading) {
      return
    }

    if (!$isAuthenticated && !isPublicPath(page.url.pathname)) {
      goto('/login')
    }
  })

  // ページ遷移時にモバイルメニューを閉じる
  // （$app/state の page はオブジェクト自体が不変なので URL を読んで遷移を追跡する）
  $effect(() => {
    void page.url.href
    showMobileMenu = false
  })

  // ブラウザのネイティブUIが参照できるようにhtml langも同期する
  $effect(() => {
    if (typeof document !== 'undefined') {
      document.documentElement.lang = $uiLocale
    }
  })

  // ログアウト処理
  async function handleLogout() {
    await authService.logout()
  }

  // ユーザーメニューの表示切り替え
  function toggleUserMenu() {
    showUserMenu = !showUserMenu
  }

  // モバイルメニューの表示切り替え
  function toggleMobileMenu() {
    showMobileMenu = !showMobileMenu
  }

  // モバイルメニューを閉じる
  function closeMobileMenu() {
    showMobileMenu = false
  }

  // クリック外で閉じる
  function handleClickOutside(event: MouseEvent) {
    if (showUserMenu && !(event.target as HTMLElement).closest('.user-menu-container')) {
      showUserMenu = false
    }
    if (
      showMobileMenu &&
      !(event.target as HTMLElement).closest('.mobile-menu-container') &&
      !(event.target as HTMLElement).closest('.mobile-menu-button')
    ) {
      showMobileMenu = false
    }
  }

  // Escapeキーで閉じる
  function handleKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape') {
      if (showUserMenu) showUserMenu = false
      if (showMobileMenu) showMobileMenu = false
    }
  }

  // 入力フィールドフォーカス時にモバイルメニューを閉じる
  function handleFocusIn(event: FocusEvent) {
    const target = event.target as HTMLElement
    const isInputField = target.matches('input, textarea, select, [contenteditable]')

    if (isInputField && page.url.pathname.includes('/drill') && showMobileMenu) {
      showMobileMenu = false
    }
  }
</script>

<svelte:window onclick={handleClickOutside} onkeydown={handleKeydown} onfocusin={handleFocusIn} />

{#if loading && !isLandingPath}
  <!-- 初期ローディング -->
  <div class="loading-screen">
    <div class="loading-spinner"></div>
  </div>
{:else}
  <!-- メインコンテンツ -->
  <div class="main-content" class:native-app={isNativeApp}>
    {#if $isAuthenticated && !page.url.pathname.includes('/auth/google/callback')}
      <div class="app-top-chrome">
        {#if isNativeApp}
          <div class="app-safe-top" aria-hidden="true"></div>
        {/if}

        <!-- ナビゲーションバー（認証済みの場合のみ表示） -->
        <nav class="navigation">
          <div class="nav-container">
            <div class="nav-header">
              <div class="nav-brand">
                <!-- モバイルメニューボタン -->
                <button
                  class="mobile-menu-button"
                  onclick={toggleMobileMenu}
                  aria-expanded={showMobileMenu}
                  aria-label={t($uiLocale, 'nav.menuOpen')}
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
                    <path
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      stroke-width="2"
                      d="M4 6h16M4 12h16M4 18h16"
                    />
                  </svg>
                </button>

                <h1 class="brand-title">TechDrill</h1>

                <!-- デスクトップ用ナビゲーションリンク -->
                <div class="nav-links">
                  <a
                    href="/drill"
                    class="nav-link"
                    class:active={page.url.pathname.startsWith('/drill')}
                  >
                    {t($uiLocale, 'nav.drill')}
                  </a>
                  <a
                    href="/questions"
                    class="nav-link"
                    class:active={page.url.pathname.startsWith('/questions')}
                  >
                    {t($uiLocale, 'nav.questionList')}
                  </a>
                  <a
                    href="/history"
                    class="nav-link"
                    class:active={page.url.pathname.startsWith('/history')}
                  >
                    {t($uiLocale, 'nav.history')}
                  </a>
                  <a
                    href="/library"
                    class="nav-link"
                    class:active={page.url.pathname.startsWith('/library')}
                  >
                    {t($uiLocale, 'nav.library')}
                  </a>
                </div>
              </div>
              <div class="nav-actions">
                <div class="user-menu-container">
                  <button
                    onclick={toggleUserMenu}
                    class="user-menu-button"
                    aria-expanded={showUserMenu}
                    aria-label={t($uiLocale, 'nav.account')}
                  >
                    <svg class="user-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor">
                      <path
                        stroke-linecap="round"
                        stroke-linejoin="round"
                        stroke-width="2"
                        d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"
                      />
                    </svg>
                    <svg class="chevron-icon" viewBox="0 0 20 20" fill="currentColor">
                      <path
                        fill-rule="evenodd"
                        d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z"
                        clip-rule="evenodd"
                      />
                    </svg>
                  </button>

                  {#if showUserMenu}
                    <div class="user-dropdown">
                      <a href="/billing" class="dropdown-item">
                        <svg
                          class="dropdown-icon"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                        >
                          <path
                            stroke-linecap="round"
                            stroke-linejoin="round"
                            stroke-width="2"
                            d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z"
                          />
                        </svg>
                        {t($uiLocale, 'nav.billing')}
                      </a>
                      <a href="/settings/account" class="dropdown-item">
                        <svg
                          class="dropdown-icon"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                        >
                          <path
                            stroke-linecap="round"
                            stroke-linejoin="round"
                            stroke-width="2"
                            d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
                          />
                        </svg>
                        {t($uiLocale, 'nav.account')}
                      </a>
                      <div class="dropdown-divider"></div>
                      <button onclick={handleLogout} class="dropdown-item logout-item">
                        <svg
                          class="dropdown-icon"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                        >
                          <path
                            stroke-linecap="round"
                            stroke-linejoin="round"
                            stroke-width="2"
                            d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1"
                          />
                        </svg>
                        {t($uiLocale, 'nav.logout')}
                      </button>
                    </div>
                  {/if}
                </div>
              </div>
            </div>
          </div>
        </nav>
      </div>

      <!-- モバイルメニュー -->
      {#if showMobileMenu}
        <div class="mobile-menu-container">
          <!-- svelte-ignore a11y_no_static_element_interactions -->
          <div
            class="mobile-menu-overlay"
            onclick={toggleMobileMenu}
            onkeydown={(event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault()
                toggleMobileMenu()
              }
            }}
            role="button"
            tabindex="0"
            aria-label={t($uiLocale, 'nav.menuClose')}
          ></div>
          <div class="mobile-menu-panel">
            <div class="mobile-menu-header">
              <h2 class="mobile-menu-title">{t($uiLocale, 'nav.menu')}</h2>
              <button
                class="mobile-menu-close"
                onclick={toggleMobileMenu}
                aria-label={t($uiLocale, 'nav.menuClose')}
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M6 18L18 6M6 6l12 12"
                  />
                </svg>
              </button>
            </div>
            <nav class="mobile-menu-nav">
              <a
                href="/drill"
                class="mobile-nav-link"
                class:active={page.url.pathname.startsWith('/drill')}
                onclick={closeMobileMenu}
              >
                <svg class="mobile-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4"
                  />
                </svg>
                {t($uiLocale, 'nav.drill')}
              </a>
              <a
                href="/questions"
                class="mobile-nav-link"
                class:active={page.url.pathname.startsWith('/questions')}
                onclick={closeMobileMenu}
              >
                <svg class="mobile-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M4 6h16M4 12h16M4 18h16"
                  />
                </svg>
                {t($uiLocale, 'nav.questionList')}
              </a>
              <a
                href="/history"
                class="mobile-nav-link"
                class:active={page.url.pathname.startsWith('/history')}
                onclick={closeMobileMenu}
              >
                <svg class="mobile-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
                  />
                </svg>
                {t($uiLocale, 'nav.history')}
              </a>
              <a
                href="/library"
                class="mobile-nav-link"
                class:active={page.url.pathname.startsWith('/library')}
                onclick={closeMobileMenu}
              >
                <svg class="mobile-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M4 19.5A2.5 2.5 0 016.5 17H20M4 19.5A2.5 2.5 0 006.5 22H20V5H6.5A2.5 2.5 0 004 7.5v12z"
                  />
                </svg>
                {t($uiLocale, 'nav.library')}
              </a>
              <div class="mobile-menu-divider"></div>
              <a
                href="/billing"
                class="mobile-nav-link"
                class:active={page.url.pathname.startsWith('/billing')}
                onclick={closeMobileMenu}
              >
                <svg class="mobile-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z"
                  />
                </svg>
                {t($uiLocale, 'nav.billing')}
              </a>
              <a href="/settings/account" class="mobile-nav-link" onclick={closeMobileMenu}>
                <svg class="mobile-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
                  />
                </svg>
                {t($uiLocale, 'nav.account')}
              </a>
              <button onclick={handleLogout} class="mobile-nav-link mobile-logout">
                <svg class="mobile-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1"
                  />
                </svg>
                {t($uiLocale, 'nav.logout')}
              </button>
            </nav>
          </div>
        </div>
      {/if}
    {/if}

    <!-- ページコンテンツ -->
    {@render children()}

    {#if CreditPurchaseDialog}
      <CreditPurchaseDialog />
    {/if}
  </div>
{/if}

<style>
  /* Global styles */
  :global(*, *::before, *::after) {
    box-sizing: border-box;
  }

  :global(body) {
    margin: 0;
    font-family:
      -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, 'Open Sans',
      'Helvetica Neue', sans-serif;
    overflow-x: hidden;
  }

  /* Loading Screen */
  .loading-screen {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    background-color: #f9fafb;
  }

  .loading-spinner {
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

  /* Main Content */
  .main-content {
    min-height: 100vh;
    background-color: #f9fafb;
  }

  .main-content.native-app {
    --native-safe-top: max(env(safe-area-inset-top, 0px), 20px);
    --native-safe-bottom: max(env(safe-area-inset-bottom, 0px), 12px);
    padding-bottom: var(--native-safe-bottom);
  }

  .app-safe-top {
    height: var(--native-safe-top, 0px);
    background: linear-gradient(180deg, rgba(255, 255, 255, 0.98), rgba(255, 255, 255, 0.94));
  }

  .app-top-chrome {
    position: sticky;
    top: 0;
    z-index: 60;
  }

  /* Navigation */
  .navigation {
    background-color: white;
    box-shadow:
      0 1px 3px 0 rgba(0, 0, 0, 0.1),
      0 1px 2px 0 rgba(0, 0, 0, 0.06);
  }

  .nav-container {
    max-width: 1400px;
    margin: 0 auto;
    padding: 0 1rem;
  }

  .nav-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    height: 4rem;
  }

  .nav-brand {
    display: flex;
    align-items: center;
    gap: 2rem;
  }

  .brand-title {
    font-size: 1.25rem;
    font-weight: 700;
    color: #111827;
    margin: 0;
  }

  .nav-links {
    display: none;
    gap: 1rem;
  }

  @media (min-width: 960px) {
    .nav-links {
      display: flex;
    }
  }

  .nav-link {
    color: #374151;
    text-decoration: none;
    padding: 0.5rem 0.75rem;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    font-weight: 500;
    transition: all 0.15s ease-in-out;
  }

  .nav-link:hover {
    color: #111827;
    background-color: #f3f4f6;
  }

  .nav-link.active {
    color: #4f46e5;
    background-color: #eef2ff;
  }

  .nav-actions {
    display: flex;
    align-items: center;
  }

  /* User Menu */
  .user-menu-container {
    position: relative;
  }

  .user-menu-button {
    display: flex;
    align-items: center;
    gap: 0.25rem;
    color: #374151;
    background: none;
    border: none;
    padding: 0.5rem;
    border-radius: 0.375rem;
    cursor: pointer;
    transition: all 0.15s ease-in-out;
  }

  .user-menu-button:hover {
    background-color: #f3f4f6;
  }

  .user-icon {
    width: 1.5rem;
    height: 1.5rem;
  }

  .chevron-icon {
    width: 1rem;
    height: 1rem;
  }

  .user-dropdown {
    position: absolute;
    right: 0;
    margin-top: 0.5rem;
    width: 14rem;
    background-color: white;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    box-shadow:
      0 10px 15px -3px rgba(0, 0, 0, 0.1),
      0 4px 6px -2px rgba(0, 0, 0, 0.05);
    z-index: 50;
  }

  .dropdown-item {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    width: 100%;
    padding: 0.75rem 1rem;
    color: #374151;
    text-decoration: none;
    font-size: 0.875rem;
    background: none;
    border: none;
    text-align: left;
    cursor: pointer;
    transition: background-color 0.15s ease-in-out;
  }

  .dropdown-item:hover {
    background-color: #f9fafb;
  }

  .dropdown-item:first-child {
    border-radius: 0.5rem 0.5rem 0 0;
  }

  .dropdown-item:last-child {
    border-radius: 0 0 0.5rem 0.5rem;
  }

  .dropdown-icon {
    width: 1.25rem;
    height: 1.25rem;
    color: #6b7280;
  }

  .dropdown-divider {
    height: 1px;
    background-color: #e5e7eb;
    margin: 0.25rem 0;
  }

  .logout-item {
    color: #dc2626;
  }

  .logout-item .dropdown-icon {
    color: #dc2626;
  }

  /* Mobile Menu Button */
  .mobile-menu-button {
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 0.5rem;
    background: none;
    border: none;
    border-radius: 0.375rem;
    cursor: pointer;
    color: #374151;
    transition: background-color 0.15s ease-in-out;
  }

  .mobile-menu-button:hover {
    background-color: #f3f4f6;
  }

  .mobile-menu-button svg {
    width: 1.5rem;
    height: 1.5rem;
  }

  @media (min-width: 960px) {
    .mobile-menu-button {
      display: none;
    }
  }

  /* Mobile Menu Container */
  .mobile-menu-container {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    bottom: 0;
    z-index: 100;
    display: flex;
  }

  .mobile-menu-overlay {
    position: absolute;
    inset: 0;
    background-color: rgba(0, 0, 0, 0.5);
    transition: opacity 0.3s ease-in-out;
  }

  .mobile-menu-panel {
    position: relative;
    background-color: white;
    width: 280px;
    max-width: 85%;
    height: 100%;
    box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.25);
    animation: slideIn 0.3s ease-out;
    display: flex;
    flex-direction: column;
  }

  .native-app .mobile-menu-panel {
    padding-top: var(--native-safe-top, 0px);
    padding-bottom: var(--native-safe-bottom, 0px);
  }

  @keyframes slideIn {
    from {
      transform: translateX(-100%);
    }
    to {
      transform: translateX(0);
    }
  }

  .mobile-menu-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 1rem;
    border-bottom: 1px solid #e5e7eb;
  }

  .mobile-menu-title {
    font-size: 1.125rem;
    font-weight: 600;
    color: #111827;
    margin: 0;
  }

  .mobile-menu-close {
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 0.5rem;
    background: none;
    border: none;
    border-radius: 0.375rem;
    cursor: pointer;
    color: #6b7280;
    transition: all 0.15s ease-in-out;
  }

  .mobile-menu-close:hover {
    background-color: #f3f4f6;
    color: #374151;
  }

  .mobile-menu-close svg {
    width: 1.25rem;
    height: 1.25rem;
  }

  .mobile-menu-nav {
    flex: 1;
    overflow-y: auto;
    padding: 0.5rem;
  }

  .mobile-nav-link {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    padding: 0.75rem 1rem;
    color: #374151;
    text-decoration: none;
    border-radius: 0.5rem;
    transition: all 0.15s ease-in-out;
    font-size: 0.9375rem;
    background: none;
    border: none;
    width: 100%;
    text-align: left;
    cursor: pointer;
  }

  .mobile-nav-link:hover {
    background-color: #f3f4f6;
    color: #111827;
  }

  .mobile-nav-link.active {
    background-color: #eef2ff;
    color: #4f46e5;
  }

  .mobile-nav-link.active .mobile-nav-icon {
    color: #4f46e5;
  }

  .mobile-nav-icon {
    width: 1.25rem;
    height: 1.25rem;
    color: #6b7280;
  }

  .mobile-menu-divider {
    height: 1px;
    background-color: #e5e7eb;
    margin: 0.5rem 0;
  }

  .mobile-logout {
    color: #dc2626;
  }

  .mobile-logout .mobile-nav-icon {
    color: #dc2626;
  }
</style>
