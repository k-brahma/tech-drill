<script>
  import DraftCard from '$lib/components/drill/DraftCard.svelte'
  import ErrorMessage from '$lib/components/common/ErrorMessage.svelte'
  import { t, uiLocale } from '$lib/i18n.js'
  import { drillService } from '$lib/services/drillService.js'

  let prompt = $state('')
  let asking = $state(false)
  let errorMessage = $state('')
  let resultMessage = $state('')
  let intent = $state('')
  let matches = $state([])
  let drafts = $state([])

  async function askLibrary() {
    const value = prompt.trim()
    if (!value || asking) return
    asking = true
    errorMessage = ''
    resultMessage = ''
    intent = ''
    matches = []
    drafts = []
    try {
      const result = await drillService.askLibrary(value)
      resultMessage = result.message || ''
      intent = result.intent
      matches = result.matches || []
      drafts = result.drafts || []
    } catch (error) {
      console.error(error)
      errorMessage =
        error?.response?.data?.message ||
        error?.response?.data?.detail ||
        t($uiLocale, 'library.askFailed')
    } finally {
      asking = false
    }
  }

  function discardDraft(draft) {
    drafts = drafts.filter((candidate) => candidate !== draft)
  }

  /** @param {KeyboardEvent} event */
  function handlePromptKeydown(event) {
    // 相談欄と同じく Ctrl+Enter / ⌘+Enter で送信
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault()
      askLibrary()
    }
  }
</script>

<svelte:head>
  <title>{t($uiLocale, 'library.pageTitle')} | TechDrill</title>
</svelte:head>

<main class="library-page">
  <header>
    <h1>{t($uiLocale, 'library.heading')}</h1>
    <p>{t($uiLocale, 'library.description')}</p>
  </header>

  <section class="ask-panel">
    <label for="library-prompt">{t($uiLocale, 'library.promptLabel')}</label>
    <textarea
      id="library-prompt"
      rows="4"
      bind:value={prompt}
      onkeydown={handlePromptKeydown}
      placeholder={t($uiLocale, 'library.promptPlaceholder')}
      disabled={asking}
    ></textarea>
    <button class="ui-btn ui-btn-ai" onclick={askLibrary} disabled={asking || !prompt.trim()}>
      {t($uiLocale, 'library.ask')}
    </button>
    {#if asking}
      <div class="progress" role="status">
        <span class="spinner" aria-hidden="true"></span>
        <span>{t($uiLocale, 'library.comparing')}</span>
      </div>
    {/if}
  </section>

  {#if errorMessage}<ErrorMessage error={errorMessage} />{/if}
  {#if resultMessage}<p class="result-message" role="status">{resultMessage}</p>{/if}

  {#if intent === 'search'}
    <div class="match-list">
      {#each matches as match (match.number)}
        <article class="match-card">
          <div>
            <h2>Q{match.number} {match.title}</h2>
            <p>{match.reason}</p>
          </div>
          <div class="match-actions">
            <a class="ui-btn ui-btn-primary" href={`/drill/${match.number}`}
              >{t($uiLocale, 'library.solve')}</a
            >
            <a class="ui-btn ui-btn-secondary" href={`/questions/${match.number}`}
              >{t($uiLocale, 'library.explanation')}</a
            >
          </div>
        </article>
      {/each}
    </div>
  {:else if intent === 'generate'}
    <div class="draft-list">
      {#each drafts as draft, index (draft)}
        <DraftCard {draft} onDiscard={() => discardDraft(draft)} />
      {/each}
    </div>
  {/if}
</main>

<style>
  .library-page {
    max-width: 900px;
    margin: 0 auto;
    padding: 2rem 1rem 3rem;
  }
  header h1 {
    margin: 0;
    color: #111827;
  }
  header p {
    color: #64748b;
  }
  .ask-panel {
    display: grid;
    gap: 0.75rem;
    margin: 1.5rem 0;
    padding: 1.25rem;
    border: 1px solid #dbe3ee;
    border-radius: 0.875rem;
    background: white;
  }
  .ask-panel label {
    font-weight: 700;
  }
  .ask-panel textarea {
    box-sizing: border-box;
    width: 100%;
    resize: vertical;
    border: 1px solid #cbd5e1;
    border-radius: 0.625rem;
    padding: 0.8rem;
    font: inherit;
  }
  .ask-panel button {
    justify-self: start;
  }
  .progress {
    display: flex;
    align-items: center;
    gap: 0.625rem;
    color: #4f46e5;
  }
  .spinner {
    width: 1rem;
    height: 1rem;
    border: 2px solid #c7d2fe;
    border-top-color: #4f46e5;
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  .result-message {
    margin: 1.5rem 0 0.75rem;
    font-weight: 700;
  }
  .match-list,
  .draft-list {
    display: grid;
    gap: 1rem;
  }
  .match-card {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 1rem 1.25rem;
    border: 1px solid #dbe3ee;
    border-radius: 0.75rem;
    background: white;
  }
  .match-card h2 {
    margin: 0;
    font-size: 1.05rem;
  }
  .match-card p {
    margin: 0.4rem 0 0;
    color: #64748b;
  }
  .match-actions {
    display: flex;
    flex-shrink: 0;
    gap: 0.5rem;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (max-width: 640px) {
    .library-page {
      padding-top: 1rem;
    }
    .match-card {
      align-items: stretch;
      flex-direction: column;
    }
  }
</style>
