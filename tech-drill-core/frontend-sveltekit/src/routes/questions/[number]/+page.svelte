<script>
  import { page } from '$app/state'
  import { onMount } from 'svelte'
  import ErrorMessage from '$lib/components/common/ErrorMessage.svelte'
  import MarkdownContent from '$lib/components/common/MarkdownContent.svelte'
  import { drillService } from '$lib/services/drillService.js'
  import { t, uiLocale } from '$lib/i18n.js'

  /** @typedef {{ url: string, label: string, note: string }} QuestionLink */
  /** @typedef {{ id: string, number: number, title: string, question_text: string, hint_text: string, answer_text: string, explanation_text: string, tags: string[], links: QuestionLink[], locally_edited_at: string | null }} Question */
  /** @typedef {{ id: number, answer_text: string, verdict: 'correct' | 'partial' | 'wrong', score: number | null, feedback: string, created_at: string }} Review */
  /** @typedef {{ id: number, role: 'user' | 'assistant', content: string, created_at: string }} ChatMessage */

  let question = $state(/** @type {Question | null} */ (null))
  let reviews = $state(/** @type {Review[]} */ ([]))
  let chatMessages = $state(/** @type {ChatMessage[]} */ ([]))
  let loading = $state(true)
  let errorMessage = $state('')

  onMount(async () => {
    try {
      const loadedQuestion = await drillService.getQuestionByNumber(page.params.number)
      question = loadedQuestion
      const [loadedReviews, thread] = await Promise.all([
        drillService.getReviews(loadedQuestion.id, { limit: 20 }).catch(() => []),
        drillService.getThread(loadedQuestion.id).catch(() => ({ messages: [] })),
      ])
      reviews = loadedReviews
      chatMessages = thread.messages
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'questions.loadFailed')
    } finally {
      loading = false
    }
  })

  const verdictSymbols = { correct: '○', partial: '△', wrong: '×' }

  /** @param {string} value */
  function formatDateTime(value) {
    return new Date(value).toLocaleString($uiLocale === 'en' ? 'en-US' : 'ja-JP')
  }
</script>

<svelte:head>
  <title>{question?.title || t($uiLocale, 'questions.pageTitle')} | TechDrill</title>
</svelte:head>

<main class="question-page">
  {#if loading}
    <p>{t($uiLocale, 'common.loading')}</p>
  {:else if errorMessage}
    <ErrorMessage error={errorMessage} />
  {:else if question}
    <header class="page-header">
      <div>
        <div class="meta-row">
          <span class="question-number">
            {t($uiLocale, 'questions.questionNumber', { number: question.number })}
          </span>
          {#if question.locally_edited_at}
            <span class="edited-badge">{t($uiLocale, 'questions.editedInApp')}</span>
          {/if}
        </div>
        <h1>{question.title}</h1>
      </div>
      <nav class="page-actions" aria-label={t($uiLocale, 'questions.pageTitle')}>
        <a class="ui-btn ui-btn-primary" href={`/drill/${question.number}`}
          >{t($uiLocale, 'questions.solveThis')}</a
        >
        <a class="ui-btn ui-btn-primary" href={`/questions/${question.number}/edit`}>
          {t($uiLocale, 'questions.edit')}
        </a>
      </nav>
    </header>

    <section class="content-card">
      <h2>{t($uiLocale, 'questions.question')}</h2>
      <MarkdownContent content={question.question_text} variant="detail" />
    </section>

    {#if question.hint_text}
      <details class="content-card">
        <summary>{t($uiLocale, 'questions.hint')}</summary>
        <MarkdownContent content={question.hint_text} variant="surface" />
      </details>
    {/if}

    <section class="content-card">
      <h2>{t($uiLocale, 'questions.answer')}</h2>
      <MarkdownContent content={question.answer_text} variant="detail" />
    </section>

    {#if question.explanation_text}
      <section class="content-card">
        <h2>{t($uiLocale, 'questions.explanation')}</h2>
        <MarkdownContent content={question.explanation_text} variant="surface" />
      </section>
    {/if}

    {#if question.links.length > 0}
      <section class="content-card">
        <h2>{t($uiLocale, 'questions.references')}</h2>
        <ul class="reference-list">
          {#each question.links as link (link.url)}
            <li>
              <a href={link.url} target="_blank" rel="noopener noreferrer">
                {link.label || link.note || link.url}
              </a>
              {#if link.note && link.label}<span> — {link.note}</span>{/if}
            </li>
          {/each}
        </ul>
      </section>
    {/if}

    {#if question.tags.length > 0}
      <section class="tag-section" aria-label={t($uiLocale, 'questions.tags')}>
        {#each question.tags as tag (tag)}<span class="tag-badge">{tag}</span>{/each}
      </section>
    {/if}

    <section class="content-card history-card">
      <h2>{t($uiLocale, 'questions.aiReviewHistory')}</h2>
      {#if reviews.length === 0}
        <p class="empty-text">{t($uiLocale, 'questions.noneYet')}</p>
      {:else}
        <div class="review-list">
          {#each reviews as review (review.id)}
            <article class="review-item">
              <div class="review-meta">
                <span class="verdict verdict-{review.verdict}"
                  >{verdictSymbols[review.verdict]}</span
                >
                {#if review.score !== null}<strong
                    >{t($uiLocale, 'drill.score', { score: review.score })}</strong
                  >{/if}
                <time datetime={review.created_at}>{formatDateTime(review.created_at)}</time>
              </div>
              <div class="answer-quote">
                <MarkdownContent content={review.answer_text} variant="surface" />
              </div>
              <MarkdownContent content={review.feedback} variant="surface" />
            </article>
          {/each}
        </div>
      {/if}
    </section>

    <section class="content-card history-card">
      <h2>{t($uiLocale, 'questions.aiConversation')}</h2>
      {#if chatMessages.length === 0}
        <p class="empty-text">{t($uiLocale, 'questions.noneYet')}</p>
      {:else}
        <div class="conversation-list">
          {#each chatMessages as message (message.id)}
            <article class="conversation-message" class:from-user={message.role === 'user'}>
              <span
                >{message.role === 'user'
                  ? t($uiLocale, 'questions.you')
                  : t($uiLocale, 'questions.ai')}</span
              >
              <MarkdownContent
                content={message.content}
                variant={message.role === 'user' ? 'surface' : 'bubble'}
              />
            </article>
          {/each}
        </div>
      {/if}
    </section>
  {/if}
</main>

<style>
  .question-page {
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

  .page-header h1 {
    margin: 0.375rem 0 0;
    color: #111827;
    font-size: 1.5rem;
  }

  .meta-row,
  .page-actions,
  .tag-section {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
  }

  .question-number {
    color: #4f46e5;
    font-weight: 700;
  }

  .edited-badge,
  .tag-badge {
    border-radius: 9999px;
    padding: 0.25rem 0.625rem;
    font-size: 0.75rem;
  }

  .edited-badge {
    background: #fef3c7;
    color: #92400e;
    font-weight: 600;
  }

  .tag-badge {
    background: #eef2ff;
    color: #4338ca;
  }

  .content-card {
    display: block;
    margin: 0 0 1rem;
    border: 1px solid #e5e7eb;
    border-radius: 0.625rem;
    background: white;
    padding: 1rem 1.125rem;
  }

  .content-card h2,
  .content-card summary {
    margin: 0 0 0.75rem;
    color: #374151;
    font-size: 0.9375rem;
    font-weight: 700;
  }

  .content-card summary {
    cursor: pointer;
  }

  .reference-list {
    margin: 0;
    padding-left: 1.25rem;
  }

  .reference-list a {
    color: #4f46e5;
    overflow-wrap: anywhere;
  }

  .history-card {
    margin-top: 1.5rem;
  }
  .empty-text {
    margin: 0;
    color: #6b7280;
  }
  .review-list,
  .conversation-list {
    display: grid;
    gap: 0.875rem;
  }
  .review-item {
    border-top: 1px solid #e5e7eb;
    padding-top: 0.875rem;
  }
  .review-item:first-child {
    border-top: 0;
    padding-top: 0;
  }
  .review-meta {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.625rem;
    margin-bottom: 0.625rem;
  }
  .review-meta time {
    margin-left: auto;
    color: #9ca3af;
    font-size: 0.75rem;
  }
  .verdict {
    display: inline-flex;
    justify-content: center;
    min-width: 2rem;
    border-radius: 9999px;
    padding: 0.2rem 0.5rem;
    background: #f3f4f6;
    font-weight: 700;
  }
  .verdict-correct {
    color: #059669;
  }
  .verdict-partial {
    color: #d97706;
  }
  .verdict-wrong {
    color: #dc2626;
  }
  .answer-quote {
    border-left: 3px solid #c7d2fe;
    padding: 0.25rem 0.75rem;
    margin-bottom: 0.625rem;
    background: #f9fafb;
  }
  .conversation-message {
    max-width: 88%;
  }
  .conversation-message.from-user {
    justify-self: end;
  }
  .conversation-message > span {
    display: block;
    margin-bottom: 0.25rem;
    color: #6b7280;
    font-size: 0.75rem;
    font-weight: 600;
  }

  @media (max-width: 640px) {
    .page-header {
      flex-direction: column;
    }
  }
</style>
