<script lang="ts">
  import type { Snippet } from 'svelte'
  import DialogShell from './DialogShell.svelte'

  type VoidHandler = () => void
  type AlertType = 'error' | 'warning' | 'info' | 'success'

  let {
    open = false,
    title = '',
    titleId = 'form-dialog-title',
    closeLabel = 'Close',
    alertMessage = '',
    alertType = 'error' as AlertType,
    onClose = () => {},
    closeOnBackdrop = true,
    mobileCloseOnBackdrop = closeOnBackdrop,
    closeOnEscape = true,
    lockBodyScroll = true,
    fullscreen = false,
    mobileFullscreen = false,
    fullscreenActive = $bindable(false),
    bodyClass = '',
    footerClass = '',
    children,
    footer,
  }: {
    open?: boolean
    title?: string
    titleId?: string
    closeLabel?: string
    alertMessage?: string
    alertType?: AlertType
    onClose?: VoidHandler
    closeOnBackdrop?: boolean
    mobileCloseOnBackdrop?: boolean
    closeOnEscape?: boolean
    lockBodyScroll?: boolean
    fullscreen?: boolean
    mobileFullscreen?: boolean
    fullscreenActive?: boolean
    bodyClass?: string
    footerClass?: string
    children?: Snippet
    footer?: Snippet
  } = $props()
</script>

<DialogShell
  {open}
  {onClose}
  {closeOnBackdrop}
  {mobileCloseOnBackdrop}
  {closeOnEscape}
  {lockBodyScroll}
  {fullscreen}
  {mobileFullscreen}
  bind:fullscreenActive
  labelledBy={titleId}
  backdropClass="form-dialog-backdrop"
  surfaceClass="form-dialog-surface"
>
  <div class="form-dialog-header">
    <h2 id={titleId}>{title}</h2>
    <button type="button" class="form-dialog-close" onclick={onClose} aria-label={closeLabel}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true">
        <path
          stroke-linecap="round"
          stroke-linejoin="round"
          stroke-width="2"
          d="M6 18L18 6M6 6l12 12"
        />
      </svg>
    </button>
  </div>

  <div class={`form-dialog-body ${bodyClass}`.trim()}>
    {#if alertMessage}
      <div class={`dialog-alert ${alertType}`.trim()} role="alert" aria-live="polite">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true">
          {#if alertType === 'success'}
            <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" stroke-width="2" />
            <polyline points="22 4 12 14.01 9 11.01" stroke-width="2" />
          {:else if alertType === 'warning'}
            <path
              d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"
              stroke-width="2"
            />
            <line x1="12" y1="9" x2="12" y2="13" stroke-width="2" />
            <line x1="12" y1="17" x2="12.01" y2="17" stroke-width="2" />
          {:else}
            <circle cx="12" cy="12" r="10" stroke-width="2" />
            <line x1="12" y1="8" x2="12" y2="12" stroke-width="2" />
            <line x1="12" y1="16" x2="12.01" y2="16" stroke-width="2" />
          {/if}
        </svg>
        <span>{alertMessage}</span>
      </div>
    {/if}

    {@render children?.()}
  </div>

  {#if footer}
    <div class={`form-dialog-footer ${footerClass}`.trim()}>
      {@render footer?.()}
    </div>
  {/if}
</DialogShell>

<style>
  :global(.form-dialog-backdrop) {
    z-index: 1000;
  }

  :global(.form-dialog-surface) {
    width: min(560px, 100%);
    max-height: 90vh;
    border-radius: 0.75rem;
    background: white;
  }

  .form-dialog-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 1.25rem 1.5rem;
    border-bottom: 1px solid #e5e7eb;
  }

  .form-dialog-header h2 {
    margin: 0;
    font-size: 1.25rem;
    font-weight: 600;
    color: #111827;
  }

  .form-dialog-close {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2rem;
    height: 2rem;
    border: none;
    border-radius: 0.375rem;
    background: transparent;
    color: #6b7280;
    cursor: pointer;
    transition:
      background-color 0.15s,
      color 0.15s;
  }

  .form-dialog-close:hover {
    background: #f3f4f6;
    color: #111827;
  }

  .form-dialog-close svg {
    width: 1.25rem;
    height: 1.25rem;
  }

  .form-dialog-body {
    padding: 1.5rem;
    overflow: auto;
  }

  .dialog-alert {
    display: flex;
    align-items: flex-start;
    gap: 0.625rem;
    margin-bottom: 1rem;
    padding: 0.8rem 0.95rem;
    border: 1px solid;
    border-radius: 0.75rem;
    font-size: 0.875rem;
    line-height: 1.55;
  }

  .dialog-alert svg {
    width: 1rem;
    height: 1rem;
    margin-top: 0.1rem;
    flex-shrink: 0;
  }

  .dialog-alert.error {
    background: #fef2f2;
    border-color: #fecaca;
    color: #991b1b;
  }

  .dialog-alert.error svg {
    color: #dc2626;
  }

  .dialog-alert.warning {
    background: #fffbeb;
    border-color: #fde68a;
    color: #92400e;
  }

  .dialog-alert.warning svg {
    color: #d97706;
  }

  .dialog-alert.info {
    background: #eff6ff;
    border-color: #bfdbfe;
    color: #1e40af;
  }

  .dialog-alert.info svg {
    color: #2563eb;
  }

  .dialog-alert.success {
    background: #f0fdf4;
    border-color: #bbf7d0;
    color: #166534;
  }

  .dialog-alert.success svg {
    color: #16a34a;
  }

  .form-dialog-footer {
    display: flex;
    justify-content: flex-end;
    gap: 0.75rem;
    padding: 1rem 1.5rem;
    border-top: 1px solid #e5e7eb;
    background: #f9fafb;
  }

  @media (max-width: 640px) {
    :global(.form-dialog-surface) {
      width: 100%;
      max-height: 100vh;
      border-radius: 0;
    }

    .form-dialog-header,
    .form-dialog-body,
    .form-dialog-footer {
      padding-left: 1rem;
      padding-right: 1rem;
    }
  }
</style>
