<script lang="ts">
  import type { Snippet } from 'svelte'

  type KeyboardHandler = (event: KeyboardEvent) => void
  type VoidHandler = () => void

  let {
    after,
    id,
    label,
    value = $bindable(''),
    placeholder = '',
    labelMinWidth = '100px',
    inputMaxWidth = '400px',
    clearable = false,
    clearTitle = '',
    onkeydown = () => {},
    onclear = () => {},
  }: {
    after?: Snippet
    id: string
    label: string
    value?: string
    placeholder?: string
    labelMinWidth?: string
    inputMaxWidth?: string
    clearable?: boolean
    clearTitle?: string
    onkeydown?: KeyboardHandler
    onclear?: VoidHandler
  } = $props()

  function handleKeydown(event: KeyboardEvent) {
    onkeydown(event)
  }

  function handleClear() {
    value = ''
    onclear()
  }
</script>

<div class="search-field">
  <label for={id} class="search-label" style={`min-width: ${labelMinWidth};`}>{label}</label>
  <div class="search-content">
    <div class="search-input-wrapper" style={`max-width: ${inputMaxWidth};`}>
      <svg
        class="search-icon"
        xmlns="http://www.w3.org/2000/svg"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <circle cx="11" cy="11" r="8"></circle>
        <path d="m21 21-4.35-4.35"></path>
      </svg>
      <input
        {id}
        type="text"
        bind:value
        onkeydown={handleKeydown}
        {placeholder}
        class="search-input"
      />
      {#if clearable && value}
        <button type="button" onclick={handleClear} class="search-clear-button" title={clearTitle}>
          ✕
        </button>
      {/if}
    </div>
    {@render after?.()}
  </div>
</div>

<style>
  .search-field {
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .search-label {
    font-size: 0.875rem;
    font-weight: 500;
    color: #374151;
    white-space: nowrap;
  }

  .search-content {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    flex: 1;
    min-width: 0;
  }

  .search-input-wrapper {
    position: relative;
    flex: 1;
    width: 100%;
  }

  .search-icon {
    position: absolute;
    left: 0.625rem;
    top: 50%;
    transform: translateY(-50%);
    color: #9ca3af;
    pointer-events: none;
  }

  .search-input {
    width: 100%;
    padding: 0.55rem 2rem 0.55rem 2.25rem;
    border: 1px solid #d1d5db;
    border-radius: 0.5rem;
    font-size: 0.875rem;
    color: #374151;
    background: white;
    transition: border-color 0.2s ease-in-out;
    box-sizing: border-box;
  }

  .search-input:focus {
    outline: none;
    border-color: #3b82f6;
    box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1);
  }

  .search-clear-button {
    position: absolute;
    right: 0.5rem;
    top: 50%;
    transform: translateY(-50%);
    background: none;
    border: none;
    color: #9ca3af;
    cursor: pointer;
    font-size: 0.75rem;
    padding: 0.125rem 0.25rem;
    line-height: 1;
  }

  .search-clear-button:hover {
    color: #374151;
  }

  @media (max-width: 768px) {
    .search-field,
    .search-content {
      flex-direction: column;
      align-items: stretch;
    }
  }
</style>
