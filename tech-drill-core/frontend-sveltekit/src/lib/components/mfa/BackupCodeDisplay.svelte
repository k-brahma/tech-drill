<script>
  import { get } from 'svelte/store'
  import { t, uiLocale } from '$lib/i18n.js'

  let { codes = [] } = $props()

  let copied = $state(false)

  function downloadBackupCodes() {
    const locale = get(uiLocale)
    const dateLocale = locale === 'en' ? 'en-US' : 'ja-JP'
    const content = `${t(locale, 'security.downloadBackupTitle')}
${t(locale, 'security.generatedAt')}: ${new Date().toLocaleString(dateLocale)}

${codes.join('\n')}

${t(locale, 'security.backupNotesTitle')}:
- ${t(locale, 'security.backupNote1')}
- ${t(locale, 'security.backupNote2')}
- ${t(locale, 'security.backupNote3')}`

    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `techdrill-backup-codes-${Date.now()}.txt`
    a.click()
    URL.revokeObjectURL(url)
  }

  async function copyToClipboard() {
    try {
      await navigator.clipboard.writeText(codes.join('\n'))
      copied = true
      setTimeout(() => (copied = false), 2000)
    } catch (err) {
      console.error('Failed to copy:', err)
    }
  }
</script>

<div class="backup-codes-container">
  <div class="backup-codes">
    {#each codes as code}
      <div class="backup-code">{code}</div>
    {/each}
  </div>

  <div class="actions">
    <button class="action-button" onclick={downloadBackupCodes}>
      <svg
        width="16"
        height="16"
        viewBox="0 0 16 16"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <path
          d="M14 10V12.6667C14 13.0203 13.8595 13.3594 13.6095 13.6095C13.3594 13.8595 13.0203 14 12.6667 14H3.33333C2.97971 14 2.64057 13.8595 2.39052 13.6095C2.14048 13.3594 2 13.0203 2 12.6667V10"
          stroke="currentColor"
          stroke-width="1.5"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
        <path
          d="M4.66666 6.66667L8 10L11.3333 6.66667"
          stroke="currentColor"
          stroke-width="1.5"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
        <path
          d="M8 10V2"
          stroke="currentColor"
          stroke-width="1.5"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </svg>
      {t($uiLocale, 'common.download')}
    </button>

    <button class="action-button" onclick={copyToClipboard}>
      {#if copied}
        <svg
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <path
            d="M13.3333 4L6 11.3333L2.66666 8"
            stroke="currentColor"
            stroke-width="1.5"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        {t($uiLocale, 'common.copied')}
      {:else}
        <svg
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <path
            d="M13.3333 5.33333H7.33333C6.59695 5.33333 6 5.93029 6 6.66667V12.6667C6 13.403 6.59695 14 7.33333 14H13.3333C14.0697 14 14.6667 13.403 14.6667 12.6667V6.66667C14.6667 5.93029 14.0697 5.33333 13.3333 5.33333Z"
            stroke="currentColor"
            stroke-width="1.5"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
          <path
            d="M3.33333 10.6667H2.66667C2.31305 10.6667 1.97391 10.5262 1.72386 10.2762C1.47381 10.0261 1.33334 9.68696 1.33334 9.33334V3.33334C1.33334 2.97972 1.47381 2.64058 1.72386 2.39053C1.97391 2.14049 2.31305 2.00001 2.66667 2.00001H8.66667C9.02029 2.00001 9.35943 2.14049 9.60948 2.39053C9.85952 2.64058 10 2.97972 10 3.33334V4.00001"
            stroke="currentColor"
            stroke-width="1.5"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        {t($uiLocale, 'common.copy')}
      {/if}
    </button>
  </div>
</div>

<style>
  .backup-codes-container {
    margin: 1rem 0;
  }

  .backup-codes {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 0.5rem;
    margin-bottom: 1rem;
  }

  .backup-code {
    background: #f9fafb;
    padding: 0.75rem;
    border: 1px solid #e5e7eb;
    border-radius: 0.25rem;
    font-family: monospace;
    text-align: center;
    user-select: all;
    font-size: 0.875rem;
  }

  .backup-code:hover {
    background: #f3f4f6;
  }

  .actions {
    display: flex;
    gap: 0.5rem;
    justify-content: center;
  }

  .action-button {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.5rem 1rem;
    background-color: white;
    color: #374151;
    border: 1px solid #d1d5db;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    font-weight: 500;
    cursor: pointer;
    transition: all 0.2s;
  }

  .action-button:hover {
    background-color: #f9fafb;
    border-color: #9ca3af;
  }

  .action-button svg {
    color: #6b7280;
  }

  @media (max-width: 480px) {
    .backup-codes {
      grid-template-columns: 1fr;
    }

    .actions {
      flex-direction: column;
    }

    .action-button {
      width: 100%;
      justify-content: center;
    }
  }
</style>
