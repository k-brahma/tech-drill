<script>
  import { fade } from 'svelte/transition'

  let {
    error = $bindable(''),
    type = 'error',
    dismissible = true,
    autoHide = true,
    autoHideDelay = 5000,
  } = $props()

  let visible = $state(false)
  let timeoutId = $state(/** @type {ReturnType<typeof setTimeout> | undefined} */ (undefined))

  $effect(() => {
    if (error) {
      visible = true
      if (autoHide && type !== 'error') {
        clearTimeout(timeoutId)
        timeoutId = setTimeout(() => {
          visible = false
        }, autoHideDelay)
      }
    }
    return () => {
      if (timeoutId) {
        clearTimeout(timeoutId)
      }
    }
  })

  function handleDismiss() {
    visible = false
    error = ''
  }
</script>

{#if error && visible}
  <div class="error-message {type}" transition:fade={{ duration: 200 }} role="alert">
    <div class="message-content">
      <span class="icon">
        {#if type === 'error'}
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="8" x2="12" y2="12" />
            <line x1="12" y1="16" x2="12.01" y2="16" />
          </svg>
        {:else if type === 'warning'}
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <path
              d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"
            />
            <line x1="12" y1="9" x2="12" y2="13" />
            <line x1="12" y1="17" x2="12.01" y2="17" />
          </svg>
        {:else if type === 'info'}
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="16" x2="12" y2="12" />
            <line x1="12" y1="8" x2="12.01" y2="8" />
          </svg>
        {:else if type === 'success'}
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
            <polyline points="22 4 12 14.01 9 11.01" />
          </svg>
        {/if}
      </span>
      <span class="message-text">{error}</span>
    </div>
    {#if dismissible}
      <button class="dismiss-button" onclick={handleDismiss} aria-label="閉じる">
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
        >
          <line x1="18" y1="6" x2="6" y2="18" />
          <line x1="6" y1="6" x2="18" y2="18" />
        </svg>
      </button>
    {/if}
  </div>
{/if}

<style>
  .error-message {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.75rem 1rem;
    margin-bottom: 1rem;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    animation: slideIn 0.3s ease-out;
  }

  @keyframes slideIn {
    from {
      transform: translateY(-10px);
      opacity: 0;
    }
    to {
      transform: translateY(0);
      opacity: 1;
    }
  }

  .message-content {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    flex: 1;
  }

  .icon {
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }

  .message-text {
    flex: 1;
    line-height: 1.5;
  }

  /* エラータイプ別のスタイル */
  .error {
    background-color: #fef2f2;
    border: 1px solid #fecaca;
    color: #991b1b;
  }

  .error .icon {
    color: #dc2626;
  }

  .warning {
    background-color: #fffbeb;
    border: 1px solid #fde68a;
    color: #92400e;
  }

  .warning .icon {
    color: #d97706;
  }

  .info {
    background-color: #eff6ff;
    border: 1px solid #bfdbfe;
    color: #1e40af;
  }

  .info .icon {
    color: #3b82f6;
  }

  .success {
    background-color: #f0fdf4;
    border: 1px solid #bbf7d0;
    color: #14532d;
  }

  .success .icon {
    color: #22c55e;
  }

  .dismiss-button {
    background: none;
    border: none;
    cursor: pointer;
    padding: 0.25rem;
    color: inherit;
    opacity: 0.6;
    transition: opacity 0.2s;
    border-radius: 0.25rem;
  }

  .dismiss-button:hover {
    opacity: 1;
    background-color: rgba(0, 0, 0, 0.05);
  }

  /* モバイル対応 */
  @media (max-width: 640px) {
    .error-message {
      font-size: 0.8125rem;
      padding: 0.625rem 0.875rem;
    }

    .message-content {
      gap: 0.5rem;
    }
  }
</style>
