<script lang="ts">
  import { browser } from '$app/environment'
  import type { Snippet } from 'svelte'

  type VoidHandler = () => void

  let {
    open = true,
    onClose = () => {},
    closeOnBackdrop = true,
    mobileCloseOnBackdrop = closeOnBackdrop,
    closeOnEscape = true,
    lockBodyScroll = true,
    fullscreen = false,
    mobileFullscreen = false,
    fullscreenActive = $bindable(false),
    labelledBy = '',
    backdropClass = '',
    surfaceClass = '',
    children,
  }: {
    open?: boolean
    onClose?: VoidHandler
    closeOnBackdrop?: boolean
    mobileCloseOnBackdrop?: boolean
    closeOnEscape?: boolean
    lockBodyScroll?: boolean
    fullscreen?: boolean
    mobileFullscreen?: boolean
    fullscreenActive?: boolean
    labelledBy?: string
    backdropClass?: string
    surfaceClass?: string
    children?: Snippet
  } = $props()

  let isMobileViewport = $state(false)
  const shouldUseFullscreen = $derived(fullscreen || (mobileFullscreen && isMobileViewport))
  const shouldCloseOnBackdrop = $derived(isMobileViewport ? mobileCloseOnBackdrop : closeOnBackdrop)

  function handleClose() {
    onClose()
  }

  function handleBackdropClick(event: MouseEvent) {
    if (!shouldCloseOnBackdrop) return
    if (event.target !== event.currentTarget) return

    handleClose()
  }

  function handleWindowKeydown(event: KeyboardEvent) {
    if (!open || !closeOnEscape || event.key !== 'Escape') return

    event.preventDefault()
    handleClose()
  }

  function stopPropagation(event: MouseEvent) {
    event.stopPropagation()
  }

  $effect(() => {
    fullscreenActive = shouldUseFullscreen
  })

  $effect(() => {
    if (!browser) return

    const mediaQuery = window.matchMedia('(max-width: 768px)')
    const updateViewport = () => {
      isMobileViewport = mediaQuery.matches
    }

    updateViewport()

    if (typeof mediaQuery.addEventListener === 'function') {
      mediaQuery.addEventListener('change', updateViewport)
      return () => mediaQuery.removeEventListener('change', updateViewport)
    }

    mediaQuery.addListener(updateViewport)
    return () => mediaQuery.removeListener(updateViewport)
  })

  $effect(() => {
    if (!browser || !open || !lockBodyScroll) return

    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    return () => {
      document.body.style.overflow = previousOverflow
    }
  })
</script>

<svelte:window onkeydown={handleWindowKeydown} />

{#if open}
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
  <div
    class={`dialog-shell-backdrop ${backdropClass}`.trim()}
    class:fullscreen={shouldUseFullscreen}
    onclick={handleBackdropClick}
  >
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div
      class={`dialog-shell-surface ${surfaceClass}`.trim()}
      class:fullscreen={shouldUseFullscreen}
      onclick={stopPropagation}
      role="dialog"
      aria-modal="true"
      aria-labelledby={labelledBy || undefined}
      tabindex="-1"
    >
      {@render children?.()}
    </div>
  </div>
{/if}

<style>
  .dialog-shell-backdrop {
    position: fixed;
    inset: 0;
    background-color: rgba(0, 0, 0, 0.5);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 1000;
    padding: 1rem;
    overscroll-behavior: contain;
  }

  .dialog-shell-backdrop.fullscreen {
    padding: 0;
    align-items: stretch;
    justify-content: stretch;
  }

  .dialog-shell-surface {
    width: 100%;
    max-width: 600px;
    max-height: 90vh;
    background-color: white;
    border-radius: 0.5rem;
    box-shadow:
      0 20px 25px -5px rgba(0, 0, 0, 0.1),
      0 10px 10px -5px rgba(0, 0, 0, 0.04);
    overflow: hidden;
    display: flex;
    flex-direction: column;
    animation: dialogShellIn 0.2s ease-out;
  }

  .dialog-shell-surface.fullscreen {
    max-width: none;
    max-height: none;
    width: 100vw;
    height: 100vh;
    height: 100dvh;
    border-radius: 0;
    box-shadow: none;
  }

  @keyframes dialogShellIn {
    from {
      opacity: 0;
      transform: translateY(-20px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
    }
  }
</style>
