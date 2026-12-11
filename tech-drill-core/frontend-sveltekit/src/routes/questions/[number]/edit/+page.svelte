<script>
  import { goto } from '$app/navigation'
  import { page } from '$app/state'
  import { onMount } from 'svelte'
  import ErrorMessage from '$lib/components/common/ErrorMessage.svelte'
  import { drillService } from '$lib/services/drillService.js'
  import { t, uiLocale } from '$lib/i18n.js'

  /** @typedef {{ url: string, label: string, note: string }} QuestionLink */
  /** @typedef {{ id: string, number: number, title: string, question_text: string, hint_text: string, answer_text: string, explanation_text: string, links: QuestionLink[] }} Question */

  let question = $state(/** @type {Question | null} */ (null))
  let title = $state('')
  let questionText = $state('')
  let hintText = $state('')
  let answerText = $state('')
  let explanationText = $state('')
  let links = $state(/** @type {QuestionLink[]} */ ([]))
  let loading = $state(true)
  let saving = $state(false)
  let errorMessage = $state('')

  onMount(async () => {
    try {
      const loadedQuestion = await drillService.getQuestionByNumber(page.params.number)
      question = loadedQuestion
      title = loadedQuestion.title || ''
      questionText = loadedQuestion.question_text || ''
      hintText = loadedQuestion.hint_text || ''
      answerText = loadedQuestion.answer_text || ''
      explanationText = loadedQuestion.explanation_text || ''
      links = loadedQuestion.links.map((link) => ({ ...link }))
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'questions.loadFailed')
    } finally {
      loading = false
    }
  })

  function addLink() {
    links = [...links, { url: '', label: '', note: '' }]
  }

  function removeLink(index) {
    links = links.filter((_, linkIndex) => linkIndex !== index)
  }

  async function save() {
    if (!question || saving) return
    saving = true
    errorMessage = ''
    try {
      await drillService.updateQuestion(question.id, {
        title,
        question_text: questionText,
        hint_text: hintText,
        answer_text: answerText,
        explanation_text: explanationText,
        links: links.filter((link) => link.url.trim()),
      })
      await goto(`/questions/${question.number}`)
    } catch (error) {
      console.error(error)
      errorMessage =
        error?.response?.data?.message ||
        error?.response?.data?.detail ||
        t($uiLocale, 'questions.saveFailed')
    } finally {
      saving = false
    }
  }
</script>

<svelte:head>
  <title>{t($uiLocale, 'questions.editPageTitle')} | TechDrill</title>
</svelte:head>

<main class="edit-page">
  <header class="page-header">
    <div>
      <p class="question-number">
        {t($uiLocale, 'questions.questionNumber', { number: page.params.number })}
      </p>
      <h1>{t($uiLocale, 'questions.editPageTitle')}</h1>
    </div>
    <a class="ui-btn ui-btn-secondary" href={`/questions/${page.params.number}`}>
      {t($uiLocale, 'questions.backToDetail')}
    </a>
  </header>

  {#if errorMessage}<ErrorMessage error={errorMessage} />{/if}

  {#if loading}
    <p>{t($uiLocale, 'common.loading')}</p>
  {:else if question}
    <p class="edit-notice">{t($uiLocale, 'questions.editNotice')}</p>

    <form
      onsubmit={(event) => {
        event.preventDefault()
        save()
      }}
    >
      <label>
        <span>{t($uiLocale, 'questions.title')}</span>
        <textarea rows="2" bind:value={title}></textarea>
      </label>
      <label>
        <span>{t($uiLocale, 'questions.questionText')}</span>
        <textarea rows="7" bind:value={questionText} required></textarea>
      </label>
      <label>
        <span>{t($uiLocale, 'questions.hintText')}</span>
        <textarea rows="4" bind:value={hintText}></textarea>
      </label>
      <label>
        <span>{t($uiLocale, 'questions.answerText')}</span>
        <textarea rows="7" bind:value={answerText} required></textarea>
      </label>
      <label>
        <span>{t($uiLocale, 'questions.explanationText')}</span>
        <textarea rows="6" bind:value={explanationText}></textarea>
      </label>

      <fieldset>
        <legend>{t($uiLocale, 'questions.references')}</legend>
        {#each links as link, index (index)}
          <div class="link-row">
            <label>
              <span>{t($uiLocale, 'questions.linkUrl', { number: index + 1 })}</span>
              <input type="url" bind:value={link.url} />
            </label>
            <label>
              <span>{t($uiLocale, 'questions.linkNote', { number: index + 1 })}</span>
              <input bind:value={link.note} />
            </label>
            <button class="ui-btn ui-btn-secondary" type="button" onclick={() => removeLink(index)}>
              {t($uiLocale, 'questions.removeLink')}
            </button>
          </div>
        {/each}
        <button class="ui-btn ui-btn-secondary" type="button" onclick={addLink}>
          {t($uiLocale, 'questions.addLink')}
        </button>
      </fieldset>

      <button class="ui-btn ui-btn-primary save-button" type="submit" disabled={saving}>
        {saving ? t($uiLocale, 'questions.saving') : t($uiLocale, 'questions.save')}
      </button>
    </form>
  {/if}
</main>

<style>
  .edit-page {
    max-width: 800px;
    margin: 0 auto;
    padding: 1.5rem 1rem 4rem;
  }

  .page-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1.25rem;
  }

  .page-header h1,
  .question-number {
    margin: 0;
  }

  .question-number {
    color: #4f46e5;
    font-weight: 700;
    margin-bottom: 0.375rem;
  }

  .edit-notice {
    border: 1px solid #fcd34d;
    border-radius: 0.5rem;
    background: #fffbeb;
    color: #92400e;
    padding: 0.75rem 1rem;
  }

  form,
  form > label,
  .link-row label {
    display: grid;
    gap: 0.5rem;
  }

  form {
    gap: 1rem;
  }

  label span,
  legend {
    color: #374151;
    font-size: 0.875rem;
    font-weight: 600;
  }

  textarea,
  input {
    width: 100%;
    box-sizing: border-box;
    border: 1px solid #d1d5db;
    border-radius: 0.5rem;
    padding: 0.625rem 0.75rem;
    font: inherit;
  }

  textarea {
    resize: vertical;
  }

  fieldset {
    display: grid;
    gap: 0.75rem;
    border: 1px solid #e5e7eb;
    border-radius: 0.625rem;
    padding: 1rem;
  }

  .link-row {
    display: grid;
    grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr) auto;
    align-items: end;
    gap: 0.75rem;
  }

  .save-button {
    justify-self: start;
  }

  @media (max-width: 640px) {
    .page-header,
    .link-row {
      display: flex;
      flex-direction: column;
      align-items: stretch;
    }
  }
</style>
