<script>
  import DialogShell from './DialogShell.svelte'
  import { t, uiLocale } from '$lib/i18n.js'

  let confirmButton = $state(/** @type {HTMLButtonElement | null} */ (null))
  let {
    open = $bindable(false),
    title = '',
    message = '',
    confirmText = '',
    dialogType = /** @type {'info' | 'success' | 'warning' | 'error'} */ ('info'),
    onconfirm = () => {},
  } = $props()

  function handleConfirm() {
    onconfirm()
    open = false
  }

  function getIconColor() {
    switch (dialogType) {
      case 'success':
        return '#10b981'
      case 'warning':
        return '#f59e0b'
      case 'error':
        return '#ef4444'
      default:
        return '#3b82f6'
    }
  }

  $effect(() => {
    if (open && confirmButton) {
      confirmButton.focus()
    }
  })
</script>

{#if open}
  <div class="info-dialog-shell">
    <DialogShell
      onClose={handleConfirm}
      labelledBy="dialog-title"
      backdropClass="dialog-backdrop"
      surfaceClass="dialog-container"
    >
      <div class="dialog-icon">
        {#if dialogType === 'success'}
          <svg
            width="48"
            height="48"
            viewBox="0 0 24 24"
            fill="none"
            stroke={getIconColor()}
            stroke-width="2"
          >
            <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path>
            <polyline points="22 4 12 14.01 9 11.01"></polyline>
          </svg>
        {:else if dialogType === 'warning'}
          <svg
            width="48"
            height="48"
            viewBox="0 0 24 24"
            fill="none"
            stroke={getIconColor()}
            stroke-width="2"
          >
            <path
              d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"
            ></path>
            <line x1="12" y1="9" x2="12" y2="13"></line>
            <line x1="12" y1="17" x2="12.01" y2="17"></line>
          </svg>
        {:else if dialogType === 'error'}
          <svg
            width="48"
            height="48"
            viewBox="0 0 24 24"
            fill="none"
            stroke={getIconColor()}
            stroke-width="2"
          >
            <circle cx="12" cy="12" r="10"></circle>
            <line x1="15" y1="9" x2="9" y2="15"></line>
            <line x1="9" y1="9" x2="15" y2="15"></line>
          </svg>
        {:else}
          <svg
            width="48"
            height="48"
            viewBox="0 0 24 24"
            fill="none"
            stroke={getIconColor()}
            stroke-width="2"
          >
            <circle cx="12" cy="12" r="10"></circle>
            <line x1="12" y1="16" x2="12" y2="12"></line>
            <line x1="12" y1="8" x2="12.01" y2="8"></line>
          </svg>
        {/if}
      </div>
      <div class="dialog-header">
        <h3 id="dialog-title">{title || t($uiLocale, 'common.notice')}</h3>
      </div>
      <div class="dialog-body">
        <p>{message}</p>
      </div>
      <div class="dialog-footer">
        <button bind:this={confirmButton} class="btn btn-primary" onclick={handleConfirm}>
          {confirmText || t($uiLocale, 'common.ok')}
        </button>
      </div>
    </DialogShell>
  </div>
{/if}

<style>
  .info-dialog-shell :global(.dialog-backdrop) {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    bottom: 0;
    background-color: rgba(0, 0, 0, 0.5);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 1000;
    animation: fadeIn 0.2s ease-out;
  }

  .info-dialog-shell :global(.dialog-container) {
    background: white;
    border-radius: 8px;
    box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15);
    max-width: 400px;
    width: 90%;
    max-height: 90vh;
    overflow: hidden;
    animation: slideIn 0.3s ease-out;
    text-align: center;
  }

  .dialog-icon {
    padding: 24px 24px 16px;
    display: flex;
    justify-content: center;
  }

  .dialog-header {
    padding: 0 24px 12px;
  }

  .dialog-header h3 {
    margin: 0;
    font-size: 1.25rem;
    font-weight: 600;
    color: #333;
  }

  .dialog-body {
    padding: 0 24px 24px;
  }

  .dialog-body p {
    margin: 0;
    color: #666;
    font-size: 1rem;
    line-height: 1.5;
  }

  .dialog-footer {
    padding: 16px 24px;
    border-top: 1px solid #e0e0e0;
    display: flex;
    justify-content: center;
  }

  .btn {
    padding: 8px 24px;
    border-radius: 6px;
    font-size: 0.875rem;
    font-weight: 500;
    cursor: pointer;
    border: none;
    transition: all 0.2s ease;
    min-width: 100px;
  }

  .btn:hover {
    transform: translateY(-1px);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  }

  .btn:active {
    transform: translateY(0);
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.1);
  }

  .btn-primary {
    background-color: #007bff;
    color: white;
  }

  .btn-primary:hover {
    background-color: #0056b3;
  }

  @keyframes fadeIn {
    from {
      opacity: 0;
    }
    to {
      opacity: 1;
    }
  }

  @keyframes slideIn {
    from {
      transform: translateY(-20px);
      opacity: 0;
    }
    to {
      transform: translateY(0);
      opacity: 1;
    }
  }

  @media (max-width: 600px) {
    .info-dialog-shell :global(.dialog-container) {
      width: 95%;
      max-width: none;
    }

    .dialog-icon {
      padding: 20px 20px 12px;
    }

    .dialog-header {
      padding: 0 20px 12px;
    }

    .dialog-body {
      padding: 0 20px 20px;
    }

    .dialog-footer {
      padding: 12px 20px;
    }
  }
</style>
