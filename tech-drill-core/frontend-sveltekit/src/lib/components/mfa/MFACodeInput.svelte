<script>
  let { value = $bindable(''), disabled = false, autofocus = false } = $props()

  /** @type {HTMLInputElement | null} */
  let inputElement = $state(null)

  $effect(() => {
    if (autofocus && inputElement) {
      inputElement.focus()
    }
  })

  function handleInput(event) {
    const target = /** @type {HTMLInputElement} */ (event.target)
    value = target.value.replace(/\D/g, '').slice(0, 6)
  }

  function handlePaste(event) {
    event.preventDefault()
    const pastedText = event.clipboardData.getData('text')
    value = pastedText.replace(/\D/g, '').slice(0, 6)
  }
</script>

<div class="code-input-wrapper">
  <input
    bind:this={inputElement}
    type="text"
    {value}
    oninput={handleInput}
    onpaste={handlePaste}
    placeholder="000000"
    maxlength="6"
    class="code-input"
    autocomplete="one-time-code"
    {disabled}
  />
  <div class="code-hint">6桁の数字</div>
</div>

<style>
  .code-input-wrapper {
    text-align: center;
    margin: 1rem 0;
  }

  .code-input {
    width: 200px;
    font-size: 1.5rem;
    text-align: center;
    letter-spacing: 0.5rem;
    padding: 0.75rem;
    border: 2px solid #e5e7eb;
    border-radius: 0.375rem;
    margin: 0 auto;
    display: block;
    font-family: monospace;
  }

  .code-input:focus {
    outline: none;
    border-color: #3b82f6;
    box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1);
  }

  .code-input:disabled {
    background-color: #f3f4f6;
    cursor: not-allowed;
  }

  .code-hint {
    font-size: 0.75rem;
    color: #6b7280;
    margin-top: 0.5rem;
  }
</style>
