<script>
  import DialogShell from './DialogShell.svelte'

  let {
    open = $bindable(false),
    title = '確認',
    message = '',
    confirmText = '削除',
    cancelText = 'キャンセル',
    confirmButtonClass = 'danger',
    onconfirm = () => {},
    oncancel = () => {},
  } = $props()
  let cancelButton = $state(/** @type {HTMLButtonElement | null} */ (null))

  function handleConfirm() {
    onconfirm()
    open = false
  }

  function handleCancel() {
    oncancel()
    open = false
  }

  $effect(() => {
    if (open && cancelButton) {
      cancelButton.focus()
    }
  })
</script>

{#if open}
  <div class="confirm-dialog-shell">
    <DialogShell
      onClose={handleCancel}
      closeOnBackdrop={false}
      labelledBy="dialog-title"
      backdropClass="dialog-backdrop"
      surfaceClass="dialog-container"
    >
      <div class="dialog-header">
        <h3 id="dialog-title">{title}</h3>
      </div>
      <div class="dialog-body">
        <p>{message}</p>
      </div>
      <div class="dialog-footer">
        <button bind:this={cancelButton} class="btn btn-cancel" onclick={handleCancel}>
          {cancelText}
        </button>
        <button class="btn btn-{confirmButtonClass}" onclick={handleConfirm}>
          {confirmText}
        </button>
      </div>
    </DialogShell>
  </div>
{/if}

<style>
  .confirm-dialog-shell :global(.dialog-backdrop) {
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

  .confirm-dialog-shell :global(.dialog-container) {
    background: white;
    border-radius: 8px;
    box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15);
    max-width: 450px;
    width: 90%;
    max-height: 90vh;
    overflow: hidden;
    animation: slideIn 0.3s ease-out;
  }

  .dialog-header {
    padding: 20px 24px;
    border-bottom: 1px solid #e0e0e0;
  }

  .dialog-header h3 {
    margin: 0;
    font-size: 1.25rem;
    font-weight: 600;
    color: #333;
  }

  .dialog-body {
    padding: 24px;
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
    justify-content: flex-end;
    gap: 12px;
  }

  .btn {
    padding: 8px 16px;
    border-radius: 6px;
    font-size: 0.875rem;
    font-weight: 500;
    cursor: pointer;
    border: none;
    transition: all 0.2s ease;
    min-width: 80px;
  }

  .btn:hover {
    transform: translateY(-1px);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  }

  .btn:active {
    transform: translateY(0);
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.1);
  }

  .btn-cancel {
    background-color: #e0e0e0;
    color: #333;
  }

  .btn-cancel:hover {
    background-color: #d0d0d0;
  }

  .btn-danger {
    background-color: #dc3545;
    color: white;
  }

  .btn-danger:hover {
    background-color: #c82333;
  }

  .btn-primary {
    background-color: #007bff;
    color: white;
  }

  .btn-primary:hover {
    background-color: #0056b3;
  }

  .btn-success {
    background-color: #28a745;
    color: white;
  }

  .btn-success:hover {
    background-color: #218838;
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
    .confirm-dialog-shell :global(.dialog-container) {
      width: 95%;
      max-width: none;
    }

    .dialog-header {
      padding: 16px 20px;
    }

    .dialog-body {
      padding: 20px;
    }

    .dialog-footer {
      padding: 12px 20px;
    }
  }
</style>
