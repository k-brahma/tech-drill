<script>
  import { untrack } from 'svelte'
  import MarkdownContent from '$lib/components/common/MarkdownContent.svelte'
  import { t, uiLocale } from '$lib/i18n.js'
  import { drillService } from '$lib/services/drillService.js'

  /** @typedef {{ url: string, reachable?: boolean, label?: string, note?: string }} DraftLink */
  /** @typedef {{ title: string, tag_name: string, question_text: string, hint_text: string, answer_text: string, explanation_text: string, links: DraftLink[] }} Draft */
  /** @type {{ draft: Draft, onDiscard?: () => void }} */
  let { draft, onDiscard = () => {} } = $props()

  let title = $state(untrack(() => draft.title || ''))
  let questionText = $state(untrack(() => draft.question_text || ''))
  let answerText = $state(untrack(() => draft.answer_text || ''))
  let selectedLinks = $state(
    untrack(() => (draft.links || []).map((link) => link.reachable !== false))
  )
  let saving = $state(false)
  let errorMessage = $state('')
  let savedQuestion = $state(/** @type {{ number: number } | null} */ (null))

  async function adoptDraft() {
    if (saving || savedQuestion || !questionText.trim() || !answerText.trim()) return
    saving = true
    errorMessage = ''
    try {
      savedQuestion = await drillService.createQuestion({
        title: title.trim(),
        tag_name: draft.tag_name || '',
        question_text: questionText.trim(),
        hint_text: draft.hint_text || '',
        answer_text: answerText.trim(),
        explanation_text: draft.explanation_text || '',
        links: (draft.links || [])
          .filter((_, index) => selectedLinks[index])
          .map((link) => ({ url: link.url, label: link.label || '', note: link.note || '' })),
      })
    } catch (error) {
      console.error(error)
      errorMessage =
        error?.response?.data?.message ||
        error?.response?.data?.detail ||
        t($uiLocale, 'library.saveFailed')
    } finally {
      saving = false
    }
  }
</script>

<article class="draft-card">
  {#if savedQuestion}
    <div class="registered" role="status">
      <strong>{t($uiLocale, 'library.registered', { number: savedQuestion.number })}</strong>
      <div class="registered-actions">
        <a class="ui-btn ui-btn-primary" href={`/drill/${savedQuestion.number}`}
          >{t($uiLocale, 'library.solve')}</a
        >
        <a class="ui-btn ui-btn-secondary" href={`/questions/${savedQuestion.number}`}
          >{t($uiLocale, 'library.explanation')}</a
        >
        <a class="ui-btn ui-btn-ghost" href={`/questions/${savedQuestion.number}/edit`}
          >{t($uiLocale, 'library.edit')}</a
        >
      </div>
    </div>
  {:else}
    <div class="draft-grid">
      <label>
        <span>{t($uiLocale, 'library.title')}</span>
        <textarea rows="2" bind:value={title} disabled={saving}></textarea>
      </label>
      <div class="tag-field">
        <span>{t($uiLocale, 'library.tag')}</span>
        <strong>{draft.tag_name || '—'}</strong>
      </div>
      <label class="wide">
        <span>{t($uiLocale, 'library.question')}</span>
        <textarea rows="4" bind:value={questionText} disabled={saving}></textarea>
      </label>
      {#if draft.hint_text}
        <section class="wide content-section">
          <h3>{t($uiLocale, 'library.hint')}</h3>
          <MarkdownContent content={draft.hint_text} variant="surface" />
        </section>
      {/if}
      <label class="wide">
        <span>{t($uiLocale, 'library.answer')}</span>
        <textarea rows="5" bind:value={answerText} disabled={saving}></textarea>
      </label>
      {#if draft.explanation_text}
        <section class="wide content-section">
          <h3>{t($uiLocale, 'library.details')}</h3>
          <MarkdownContent content={draft.explanation_text} variant="surface" />
        </section>
      {/if}
      {#if draft.links?.length}
        <section class="wide links-section">
          <h3>{t($uiLocale, 'library.references')}</h3>
          <ul>
            {#each draft.links as link, index (link.url)}
              <li class:unreachable={link.reachable === false}>
                <input
                  id={`draft-link-${index}-${link.url}`}
                  type="checkbox"
                  bind:checked={selectedLinks[index]}
                  aria-label={t($uiLocale, 'library.saveLink', { url: link.url })}
                  disabled={saving}
                />
                <div>
                  <a href={link.url} target="_blank" rel="noopener noreferrer">{link.url}</a>
                  {#if link.reachable === false}
                    <p class="link-warning">⚠ {t($uiLocale, 'library.unreachable')}</p>
                  {/if}
                </div>
              </li>
            {/each}
          </ul>
        </section>
      {/if}
    </div>
    {#if errorMessage}<p class="error-text" role="alert">{errorMessage}</p>{/if}
    <div class="draft-actions">
      <button
        class="ui-btn ui-btn-ai"
        onclick={adoptDraft}
        disabled={saving || !questionText.trim() || !answerText.trim()}
      >
        {saving ? t($uiLocale, 'library.saving') : t($uiLocale, 'library.adopt')}
      </button>
      <button class="ui-btn ui-btn-ghost" onclick={() => onDiscard()} disabled={saving}
        >{t($uiLocale, 'library.discard')}</button
      >
    </div>
  {/if}
</article>

<style>
  .draft-card {
    background: white;
    border: 1px solid #dbe3ee;
    border-radius: 0.875rem;
    padding: 1.25rem;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.06);
  }
  .draft-grid {
    display: grid;
    grid-template-columns: minmax(0, 2fr) minmax(10rem, 1fr);
    gap: 1rem;
  }
  label,
  .tag-field {
    display: flex;
    flex-direction: column;
    gap: 0.375rem;
  }
  label > span,
  .tag-field > span {
    color: #475569;
    font-size: 0.8rem;
    font-weight: 700;
  }
  textarea {
    box-sizing: border-box;
    width: 100%;
    resize: vertical;
    border: 1px solid #cbd5e1;
    border-radius: 0.5rem;
    padding: 0.65rem 0.75rem;
    font: inherit;
  }
  .tag-field strong {
    align-self: flex-start;
    border-radius: 999px;
    background: #eef2ff;
    color: #4338ca;
    padding: 0.35rem 0.75rem;
  }
  .wide {
    grid-column: 1 / -1;
  }
  .content-section h3,
  .links-section h3 {
    margin: 0 0 0.5rem;
    font-size: 0.9rem;
  }
  .links-section ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .links-section li {
    display: flex;
    align-items: flex-start;
    gap: 0.65rem;
    padding: 0.5rem 0;
    overflow-wrap: anywhere;
  }
  .links-section input {
    margin-top: 0.2rem;
  }
  .link-warning {
    margin: 0.25rem 0 0;
    color: #b45309;
    font-size: 0.85rem;
  }
  .draft-actions,
  .registered-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.625rem;
    margin-top: 1rem;
  }
  .registered {
    color: #166534;
  }
  .registered strong {
    display: block;
    font-size: 1.05rem;
  }
  .error-text {
    color: #dc2626;
  }
  @media (max-width: 640px) {
    .draft-card {
      padding: 1rem;
    }
    .draft-grid {
      grid-template-columns: 1fr;
    }
    .wide {
      grid-column: auto;
    }
  }
</style>
