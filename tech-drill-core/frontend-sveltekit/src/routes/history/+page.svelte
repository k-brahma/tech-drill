<script>
  import { onMount } from 'svelte'
  import ErrorMessage from '$lib/components/common/ErrorMessage.svelte'
  import { drillService } from '$lib/services/drillService.js'
  import { t, uiLocale } from '$lib/i18n.js'

  /** @typedef {{ id: number, name: string, question_count: number }} Tag */
  /** @typedef {{ total_questions: number, answered_questions: number, total_answers: number, weak_questions: number, tags: Tag[] }} Summary */
  /** @typedef {{ question_id: string, question_number: number, question_title: string, seen_at: string, last_result: 'correct' | 'partial' | 'wrong' | null }} Encounter */
  /** @typedef {{ id: number, question_id: string, question_number: number, question_title: string, result: 'correct' | 'partial' | 'wrong', answered_at: string }} HistoryRecord */

  let summary = $state(/** @type {Summary | null} */ (null))
  let encounters = $state(/** @type {Encounter[]} */ ([]))
  let history = $state(/** @type {HistoryRecord[]} */ ([]))
  let loading = $state(true)
  let errorMessage = $state('')
  const resultSymbols = { correct: '○', partial: '△', wrong: '×' }

  onMount(async () => {
    try {
      ;[summary, encounters, history] = await Promise.all([
        drillService.getSummary(),
        drillService.getEncounters({ limit: 30 }),
        drillService.getHistory({ limit: 100 }),
      ])
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'history.loadFailed')
    } finally {
      loading = false
    }
  })

  /** @param {string} value */
  function formatDateTime(value) {
    return new Date(value).toLocaleString($uiLocale === 'en' ? 'en-US' : 'ja-JP', {
      month: 'numeric',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  }
</script>

<svelte:head><title>{t($uiLocale, 'history.pageTitle')} | TechDrill</title></svelte:head>

<main class="history-page">
  <h1 class="page-title">{t($uiLocale, 'history.heading')}</h1>
  {#if errorMessage}<ErrorMessage error={errorMessage} />{/if}
  {#if loading}
    <p class="muted">{t($uiLocale, 'history.loading')}</p>
  {:else}
    {#if summary}
      <div class="summary-grid">
        <div class="summary-card">
          <strong>{summary.total_questions}</strong><span>{t($uiLocale, 'history.totalCards')}</span
          >
        </div>
        <div class="summary-card">
          <strong>{summary.answered_questions}</strong><span
            >{t($uiLocale, 'history.answeredCards')}</span
          >
        </div>
        <div class="summary-card">
          <strong>{summary.total_answers}</strong><span>{t($uiLocale, 'history.totalAnswers')}</span
          >
        </div>
        <div class="summary-card weak">
          <strong>{summary.weak_questions}</strong><span>{t($uiLocale, 'history.weakCards')}</span>
        </div>
      </div>
      <div class="tags-row">
        {#each summary.tags as tag (tag.id)}<span>{tag.name}（{tag.question_count}）</span>{/each}
      </div>
    {/if}

    <section class="history-section">
      <h2>{t($uiLocale, 'history.recentEncounters')}</h2>
      {#if !encounters.length}
        <p class="muted">{t($uiLocale, 'history.noEncounters')}</p>
      {:else}
        <div class="history-list">
          {#each encounters as record (record.question_id)}
            <article class="history-row">
              <span class="result-badge result-{record.last_result || 'unrated'}">
                {record.last_result
                  ? resultSymbols[record.last_result]
                  : t($uiLocale, 'history.unrated')}
              </span>
              <div class="question-info">
                <strong
                  >Q{String(record.question_number).padStart(2, '0')}
                  {record.question_title}</strong
                ><time datetime={record.seen_at}>{formatDateTime(record.seen_at)}</time>
              </div>
              <nav class="row-actions" aria-label={`Q${record.question_number}`}>
                <a href={`/drill/${record.question_number}`}>{t($uiLocale, 'history.solve')}</a>
                <a href={`/questions/${record.question_number}`}
                  >{t($uiLocale, 'history.explanation')}</a
                >
              </nav>
            </article>
          {/each}
        </div>
      {/if}
    </section>

    <section class="history-section">
      <h2>{t($uiLocale, 'history.recentSelfRatings')}</h2>
      <p class="section-note">{t($uiLocale, 'history.selfRatingNote')}</p>
      {#if !history.length}
        <p class="muted">
          {t($uiLocale, 'history.emptyPrefix')} <a href="/drill">{t($uiLocale, 'history.start')}</a>
        </p>
      {:else}
        <div class="history-list">
          {#each history as record (record.id)}
            <article class="history-row">
              <span class="result-badge result-{record.result}">{resultSymbols[record.result]}</span
              >
              <div class="question-info">
                <strong
                  >Q{String(record.question_number).padStart(2, '0')}
                  {record.question_title}</strong
                ><time datetime={record.answered_at}>{formatDateTime(record.answered_at)}</time>
              </div>
              <nav class="row-actions" aria-label={`Q${record.question_number}`}>
                <a href={`/drill/${record.question_number}`}>{t($uiLocale, 'history.solve')}</a>
                <a href={`/questions/${record.question_number}`}
                  >{t($uiLocale, 'history.explanation')}</a
                >
              </nav>
            </article>
          {/each}
        </div>
      {/if}
    </section>
  {/if}
</main>

<style>
  .history-page {
    max-width: 800px;
    margin: 0 auto;
    padding: 1.5rem 1rem 4rem;
  }
  .page-title {
    font-size: 1.375rem;
    color: #111827;
    margin: 0 0 1.25rem;
  }
  .summary-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 0.75rem;
    margin-bottom: 1rem;
  }
  .summary-card {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    text-align: center;
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    padding: 1rem 0.5rem;
    color: #6b7280;
    font-size: 0.75rem;
  }
  .summary-card strong {
    color: #111827;
    font-size: 1.5rem;
  }
  .summary-card.weak strong {
    color: #dc2626;
  }
  .tags-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-bottom: 1.5rem;
  }
  .tags-row span {
    background: #f3f4f6;
    color: #6b7280;
    font-size: 0.75rem;
    padding: 0.25rem 0.7rem;
    border-radius: 9999px;
  }
  .history-section {
    margin-top: 1.75rem;
  }
  .history-section h2 {
    font-size: 1rem;
    color: #111827;
    margin: 0 0 0.5rem;
  }
  .section-note,
  .muted {
    color: #6b7280;
    font-size: 0.875rem;
  }
  .section-note {
    margin: 0 0 0.75rem;
  }
  .history-list {
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    overflow: hidden;
  }
  .history-row {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    padding: 0.75rem 1rem;
    border-bottom: 1px solid #f3f4f6;
    font-size: 0.875rem;
  }
  .history-row:last-child {
    border-bottom: 0;
  }
  .result-badge {
    min-width: 2.5rem;
    text-align: center;
    font-weight: 700;
    border-radius: 9999px;
    padding: 0.2rem 0.45rem;
    background: #f3f4f6;
  }
  .result-correct {
    color: #059669;
  }
  .result-partial {
    color: #d97706;
  }
  .result-wrong {
    color: #dc2626;
  }
  .result-unrated {
    color: #6b7280;
    font-size: 0.75rem;
  }
  .question-info {
    display: flex;
    flex: 1;
    min-width: 0;
    flex-direction: column;
    gap: 0.2rem;
  }
  .question-info strong {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: #374151;
  }
  .question-info time {
    color: #9ca3af;
    font-size: 0.8125rem;
  }
  .row-actions {
    display: flex;
    gap: 0.625rem;
  }
  .row-actions a {
    color: #4f46e5;
    text-decoration: none;
    font-weight: 600;
  }
  .row-actions a:hover {
    text-decoration: underline;
  }
  @media (max-width: 640px) {
    .summary-grid {
      grid-template-columns: repeat(2, 1fr);
    }
    .history-row {
      align-items: flex-start;
      flex-wrap: wrap;
    }
    .row-actions {
      width: 100%;
      padding-left: 3.25rem;
    }
  }
</style>
