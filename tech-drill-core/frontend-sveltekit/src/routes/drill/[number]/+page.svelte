<script>
  import { goto } from '$app/navigation'
  import { page } from '$app/state'
  import ErrorMessage from '$lib/components/common/ErrorMessage.svelte'
  import MarkdownContent from '$lib/components/common/MarkdownContent.svelte'
  import DraftCard from '$lib/components/drill/DraftCard.svelte'
  import { drillService } from '$lib/services/drillService.js'
  import { t, uiLocale } from '$lib/i18n.js'

  /** @typedef {{ url: string, label: string, note: string }} QuestionLink */
  /** @typedef {{ id: string, number: number, title: string, question_text: string, hint_text: string, answer_text: string, explanation_text: string, tags: string[], links: QuestionLink[] }} Question */
  /** @typedef {{ id: string, mode: 'endless' | 'set', set_size: number | null, answered: number, correct: number, partial: number, wrong: number }} DrillSession */
  /** @typedef {{ id?: number, role: 'user' | 'assistant', content: string, created_at?: string }} ChatMessage */
  /** @typedef {{ review_id: number, verdict: 'correct' | 'partial' | 'wrong', score: number | null, feedback: string }} GradeReview */

  let question = $state(/** @type {Question | null} */ (null))
  let session = $state(/** @type {DrillSession | null} */ (null))
  let activeSessionId = $state(/** @type {string | null} */ (null))
  let loading = $state(true)
  let errorMessage = $state('')
  let showHint = $state(false)
  let showAnswer = $state(false)
  let answerRecorded = $state(false)

  let writtenAnswer = $state('')
  let gradeReview = $state(/** @type {GradeReview | null} */ (null))
  let grading = $state(false)
  let gradeError = $state('')

  let chatOpen = $state(false)
  let chatMessages = $state(/** @type {ChatMessage[]} */ ([]))
  let chatInput = $state('')
  let chatStreaming = $state(false)
  let chatStreamText = $state('')
  let chatError = $state('')
  let chatDrafting = $state(false)
  let chatDraftMessage = $state('')
  let chatDrafts = $state([])
  // 問題を開くたびに増える。AI 応答が返ったときに別の問題へ移っていれば捨てる
  let loadSequence = 0
  let chatAbortController = /** @type {AbortController | null} */ (null)
  const gradeResults = /** @type {const} */ (['correct', 'partial', 'wrong'])

  $effect(() => {
    const number = page.params.number
    if (number) void loadQuestion(number, page.url.searchParams.get('session'))
  })

  /** @param {string} number @param {string | null} sessionId */
  async function loadQuestion(number, sessionId) {
    const sequence = ++loadSequence
    loading = true
    errorMessage = ''
    question = null
    session = null
    activeSessionId = sessionId
    showHint = false
    showAnswer = false
    answerRecorded = false
    resetGrading()
    resetChat()
    try {
      const [loadedQuestion, loadedSession] = await Promise.all([
        drillService.getQuestionByNumber(number, { markSeen: true }),
        sessionId ? drillService.getSession(sessionId) : Promise.resolve(null),
      ])
      if (sequence !== loadSequence) return
      question = loadedQuestion
      session = loadedSession
    } catch (error) {
      console.error(error)
      if (sequence === loadSequence) errorMessage = t($uiLocale, 'drill.loadQuestionFailed')
    } finally {
      if (sequence === loadSequence) loading = false
    }
  }

  function resetGrading() {
    writtenAnswer = ''
    gradeReview = null
    grading = false
    gradeError = ''
  }

  async function gradeWrittenAnswer() {
    const currentQuestion = question
    const answerText = writtenAnswer.trim()
    if (!currentQuestion || !answerText || grading) return
    const sequence = loadSequence
    grading = true
    gradeError = ''
    try {
      const review = await drillService.gradeAnswer(currentQuestion.id, answerText)
      if (sequence !== loadSequence) return
      gradeReview = review
    } catch (error) {
      console.error(error)
      if (sequence !== loadSequence) return
      gradeError =
        error?.response?.data?.message ||
        error?.response?.data?.detail ||
        t($uiLocale, 'drill.gradeFailed')
    } finally {
      if (sequence === loadSequence) grading = false
    }
  }

  /** @param {'correct' | 'partial' | 'wrong'} result */
  function gradeButtonLabel(result) {
    const symbols = { correct: '○', partial: '△', wrong: '×' }
    return gradeReview?.verdict === result
      ? `${symbols[result]}（${t($uiLocale, 'drill.aiRecommendation')}）`
      : symbols[result]
  }

  /** @param {'correct' | 'partial' | 'wrong'} result */
  async function answer(result) {
    const currentQuestion = question
    if (!currentQuestion || loading || answerRecorded) return
    loading = true
    errorMessage = ''
    try {
      await drillService.recordAnswer({
        questionId: currentQuestion.id,
        result,
        sessionId: activeSessionId,
      })
      answerRecorded = true
      if (session) {
        session = {
          ...session,
          answered: session.answered + 1,
          [result]: session[result] + 1,
        }
      }
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'drill.recordFailed')
    } finally {
      loading = false
    }
  }

  /** @param {'previous' | 'next' | 'random'} direction */
  async function navigateQuestion(direction) {
    const currentQuestion = question
    if (!currentQuestion || loading) return
    loading = true
    errorMessage = ''
    try {
      if (!activeSessionId) {
        const data =
          direction === 'random'
            ? await drillService.getNextQuestion()
            : await drillService.getAdjacentQuestion(currentQuestion.number, direction)
        if (data.question) {
          await goto(`/drill/${data.question.number}`)
        } else {
          errorMessage = data.message || t($uiLocale, 'drill.navigationEnd')
        }
        return
      }

      if (
        direction !== 'previous' &&
        session?.mode === 'set' &&
        session.set_size !== null &&
        session.answered >= session.set_size
      ) {
        await drillService.completeSession(activeSessionId)
        await goto(`/drill/result/${activeSessionId}`)
        return
      }

      let data =
        direction === 'random'
          ? await drillService.getSessionNext(activeSessionId)
          : await drillService.getSessionAdjacent(
              activeSessionId,
              currentQuestion.number,
              direction
            )
      if (direction === 'next' && !data.question) {
        data = await drillService.getSessionNext(activeSessionId)
      }
      if (data.question) {
        await goto(`/drill/${data.question.number}?session=${encodeURIComponent(activeSessionId)}`)
      } else if (direction !== 'previous') {
        await drillService.completeSession(activeSessionId)
        const message = data.message ? `?message=${encodeURIComponent(data.message)}` : ''
        await goto(`/drill/result/${activeSessionId}${message}`)
      } else {
        errorMessage = data.message || t($uiLocale, 'drill.navigationEnd')
      }
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'drill.loadNextFailed')
    } finally {
      loading = false
    }
  }

  async function finishDrill() {
    if (!activeSessionId || loading) return
    loading = true
    try {
      await drillService.completeSession(activeSessionId)
      await goto(`/drill/result/${activeSessionId}`)
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'drill.finishFailed')
    } finally {
      loading = false
    }
  }

  function resetChat() {
    chatAbortController?.abort()
    chatAbortController = null
    chatOpen = false
    chatMessages = []
    chatInput = ''
    chatStreaming = false
    chatStreamText = ''
    chatError = ''
    chatDrafting = false
    chatDraftMessage = ''
    chatDrafts = []
  }

  async function toggleChat() {
    chatOpen = !chatOpen
    if (!chatOpen || !question) return
    const sequence = loadSequence
    try {
      const thread = await drillService.getThread(question.id)
      if (sequence !== loadSequence) return
      chatMessages = thread.messages
    } catch (error) {
      console.error(error)
      if (sequence === loadSequence) chatError = t($uiLocale, 'drill.loadChatFailed')
    }
  }

  async function sendChat() {
    const message = chatInput.trim()
    const currentQuestion = question
    if (!message || chatStreaming || !currentQuestion) return
    chatInput = ''
    chatError = ''
    chatMessages = [...chatMessages, { role: 'user', content: message }]
    chatStreaming = true
    chatStreamText = ''
    const sequence = loadSequence
    const controller = new AbortController()
    chatAbortController = controller
    try {
      await drillService.streamChat(currentQuestion.id, message, {
        signal: controller.signal,
        onDelta: (text) => {
          if (sequence === loadSequence) chatStreamText += text
        },
        onDone: () => {
          if (sequence !== loadSequence) return
          chatMessages = [...chatMessages, { role: 'assistant', content: chatStreamText }]
          chatStreamText = ''
          chatStreaming = false
        },
        onError: (message) => {
          if (sequence !== loadSequence) return
          chatError = message
          chatStreaming = false
        },
      })
    } finally {
      if (chatAbortController === controller) chatAbortController = null
      if (sequence === loadSequence) chatStreaming = false
    }
  }

  async function createDraftFromChat() {
    const currentQuestion = question
    if (!currentQuestion || chatStreaming || chatDrafting || !chatHasRoundTrip) return
    const sequence = loadSequence
    chatDrafting = true
    chatError = ''
    chatDraftMessage = ''
    try {
      const result = await drillService.createDraftFromChat(currentQuestion.id, chatInput.trim())
      if (sequence !== loadSequence) return
      chatDraftMessage = result.message || ''
      chatDrafts = [...chatDrafts, ...(result.drafts || [])]
    } catch (error) {
      console.error(error)
      if (sequence !== loadSequence) return
      chatError =
        error?.response?.data?.message ||
        error?.response?.data?.detail ||
        t($uiLocale, 'drill.createFromChatFailed')
    } finally {
      if (sequence === loadSequence) chatDrafting = false
    }
  }

  function discardChatDraft(draft) {
    chatDrafts = chatDrafts.filter((candidate) => candidate !== draft)
  }

  /** @param {KeyboardEvent} event */
  function handleChatKeydown(event) {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault()
      sendChat()
    }
  }

  const progressLabel = $derived(
    session?.mode === 'set'
      ? t($uiLocale, 'drill.progress', { answered: session.answered, total: session.set_size })
      : ''
  )
  const chatHasRoundTrip = $derived(
    chatMessages.some((message) => message.role === 'user') &&
      chatMessages.some((message) => message.role === 'assistant')
  )
</script>

<svelte:head>
  <title>{question?.title || t($uiLocale, 'drill.pageTitle')} | TechDrill</title>
</svelte:head>

<main class="drill-page">
  {#if errorMessage}<ErrorMessage error={errorMessage} />{/if}
  {#if loading && !question}
    <p>{t($uiLocale, 'common.loading')}</p>
  {:else if question}
    <section class="question-card">
      <div class="question-meta">
        <span class="question-number">Q{String(question.number).padStart(2, '0')}</span>
        {#each question.tags as tag (tag)}<span class="tag-badge">{tag}</span>{/each}
        {#if progressLabel}<span class="progress-label">{progressLabel}</span>{/if}
        {#if activeSessionId}
          <button class="quit-button" onclick={finishDrill} disabled={loading}
            >{t($uiLocale, 'drill.finish')}</button
          >
        {/if}
      </div>

      <div class="question-text">
        <MarkdownContent content={question.question_text} variant="detail" />
      </div>

      <div class="written-answer-section">
        <label for="written-answer">{t($uiLocale, 'drill.writtenAnswer')}</label>
        <textarea
          id="written-answer"
          bind:value={writtenAnswer}
          rows="5"
          placeholder={t($uiLocale, 'drill.writtenAnswerPlaceholder')}
          disabled={grading}
        ></textarea>
        <button
          class="ui-btn ui-btn-ai grade-with-ai"
          onclick={gradeWrittenAnswer}
          disabled={grading || !writtenAnswer.trim()}
        >
          {grading ? t($uiLocale, 'drill.grading') : t($uiLocale, 'drill.gradeWithAi')}
        </button>
      </div>
      {#if gradeError}<p class="error-text" role="alert">{gradeError}</p>{/if}
      {#if gradeReview}
        <section class="grade-review" aria-label={t($uiLocale, 'drill.aiReview')}>
          <div class="grade-review-heading">
            <span class="verdict-badge verdict-{gradeReview.verdict}"
              >{gradeButtonLabel(gradeReview.verdict)}</span
            >
            {#if gradeReview.score !== null}<strong
                >{t($uiLocale, 'drill.score', { score: gradeReview.score })}</strong
              >{/if}
          </div>
          <MarkdownContent content={gradeReview.feedback} variant="surface" />
        </section>
      {/if}

      {#if !showAnswer}
        <div class="reveal-actions">
          {#if question.hint_text && !showHint}<button
              class="ui-btn ui-btn-secondary"
              onclick={() => (showHint = true)}>{t($uiLocale, 'drill.showHint')}</button
            >{/if}
          <button class="ui-btn ui-btn-primary" onclick={() => (showAnswer = true)}
            >{t($uiLocale, 'drill.showAnswer')}</button
          >
        </div>
      {/if}
      {#if showHint && !showAnswer}<div class="hint-box">
          <MarkdownContent content={question.hint_text} variant="surface" />
        </div>{/if}

      {#if showAnswer}
        <div class="answer-box">
          <h2>{t($uiLocale, 'drill.answer')}</h2>
          <MarkdownContent content={question.answer_text} variant="detail" />
        </div>
        {#if question.explanation_text}<details class="explanation" open>
            <summary>{t($uiLocale, 'drill.explanation')}</summary><MarkdownContent
              content={question.explanation_text}
              variant="surface"
            />
          </details>{/if}
        {#if question.links.length}
          <div class="links-box">
            <h3>{t($uiLocale, 'drill.references')}</h3>
            <ul>
              {#each question.links as link (link.url)}<li>
                  <a href={link.url} target="_blank" rel="noopener noreferrer"
                    >{link.label || link.url}</a
                  >{#if link.note}<span>（{link.note}）</span>{/if}
                </li>{/each}
            </ul>
          </div>
        {/if}
        <div class="grade-actions">
          <span>{t($uiLocale, 'drill.selfGrade')}</span>
          {#each gradeResults as result}
            <button
              class="grade-button grade-{result}"
              class:recommended={gradeReview?.verdict === result}
              aria-label={gradeButtonLabel(result)}
              onclick={() => answer(result)}
              disabled={loading || answerRecorded}
              >{result === 'correct' ? '○' : result === 'partial' ? '△' : '×'}</button
            >
          {/each}
        </div>
        {#if answerRecorded && !activeSessionId}
          <div class="standalone-actions" role="status">
            <span>{t($uiLocale, 'drill.answerRecorded')}</span>
            <a class="ui-btn ui-btn-secondary" href={`/questions/${question.number}`}
              >{t($uiLocale, 'drill.viewExplanation')}</a
            >
            <a class="ui-btn ui-btn-primary" href="/drill">{t($uiLocale, 'drill.backToSetup')}</a>
          </div>
        {/if}
      {/if}

      <nav class="question-navigation" aria-label={t($uiLocale, 'drill.questionNavigation')}>
        <button
          class="ui-btn ui-btn-secondary"
          onclick={() => navigateQuestion('previous')}
          disabled={loading}>{t($uiLocale, 'drill.previousQuestion')}</button
        >
        <button
          class="ui-btn ui-btn-secondary"
          onclick={() => navigateQuestion('random')}
          disabled={loading}>{t($uiLocale, 'drill.randomQuestion')}</button
        >
        <button
          class="ui-btn ui-btn-primary"
          onclick={() => navigateQuestion('next')}
          disabled={loading}>{t($uiLocale, 'drill.nextQuestion')}</button
        >
      </nav>

      <div class="chat-section">
        <button class="ui-btn ui-btn-ai" onclick={toggleChat}
          >{chatOpen ? t($uiLocale, 'drill.closeChat') : t($uiLocale, 'drill.openChat')}</button
        >
        {#if chatOpen}
          <div class="chat-panel">
            {#if !chatMessages.length && !chatStreaming}<p class="muted">
                {t($uiLocale, 'drill.chatEmpty')}
              </p>{/if}
            {#each chatMessages as message, index (index)}
              <div class="chat-message" class:from-user={message.role === 'user'}>
                {#if message.role === 'assistant'}<MarkdownContent
                    content={message.content}
                    variant="bubble"
                  />{:else}<p>{message.content}</p>{/if}
              </div>
            {/each}
            {#if chatStreaming}<div class="chat-message">
                <MarkdownContent
                  content={chatStreamText || '…'}
                  variant="bubble"
                  deferDiagrams={true}
                />
              </div>{/if}
            {#if chatError}<p class="error-text">{chatError}</p>{/if}
            <div class="chat-input-row">
              <textarea
                bind:value={chatInput}
                onkeydown={handleChatKeydown}
                rows="10"
                placeholder={t($uiLocale, 'drill.chatPlaceholder')}
                disabled={chatStreaming || chatDrafting}
              ></textarea>
              <div class="chat-buttons">
                <button
                  class="ui-btn ui-btn-primary"
                  onclick={sendChat}
                  disabled={chatStreaming || chatDrafting || !chatInput.trim()}
                  >{t($uiLocale, 'drill.send')}</button
                >
                <button
                  class="ui-btn ui-btn-secondary create-card-button"
                  onclick={createDraftFromChat}
                  disabled={chatStreaming || chatDrafting || !chatHasRoundTrip}
                  >{t($uiLocale, 'drill.createFromChat')}</button
                >
              </div>
            </div>
            {#if chatDrafting}
              <p class="draft-progress" role="status">
                <span class="draft-spinner" aria-hidden="true"></span>
                {t($uiLocale, 'drill.creatingFromChat')}
              </p>
            {/if}
            {#if chatDraftMessage}<p class="draft-message" role="status">{chatDraftMessage}</p>{/if}
            {#if chatDrafts.length}
              <div class="chat-drafts">
                {#each chatDrafts as draft (draft)}
                  <DraftCard {draft} onDiscard={() => discardChatDraft(draft)} />
                {/each}
              </div>
            {/if}
          </div>
        {/if}
      </div>
    </section>
  {/if}
</main>

<style>
  .drill-page {
    max-width: 760px;
    margin: 0 auto;
    padding: 1.5rem 1rem 4rem;
  }
  .question-card {
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 0.75rem;
    padding: 1.5rem;
    box-shadow: 0 1px 3px rgb(0 0 0 / 6%);
  }
  .question-meta,
  .grade-actions,
  .grade-review-heading,
  .standalone-actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.75rem;
  }
  .question-meta {
    margin-bottom: 1rem;
  }
  .question-number {
    font-weight: 700;
    color: #4f46e5;
    font-size: 1.0625rem;
  }
  .tag-badge {
    background: #f3f4f6;
    color: #6b7280;
    font-size: 0.75rem;
    padding: 0.2rem 0.6rem;
    border-radius: 9999px;
  }
  .progress-label,
  .muted {
    color: #6b7280;
    font-size: 0.8125rem;
  }
  .quit-button {
    margin-left: auto;
    border: 0;
    background: none;
    color: #9ca3af;
    text-decoration: underline;
    cursor: pointer;
  }
  .question-text {
    margin-bottom: 1.25rem;
  }
  .written-answer-section {
    display: grid;
    gap: 0.625rem;
    margin: 1.25rem 0;
  }
  .written-answer-section label {
    font-size: 0.875rem;
    font-weight: 600;
    color: #374151;
  }
  .written-answer-section textarea,
  .chat-input-row textarea {
    width: 100%;
    box-sizing: border-box;
    border: 1px solid #d1d5db;
    border-radius: 0.5rem;
    padding: 0.75rem;
    font: inherit;
    resize: vertical;
  }
  .grade-with-ai {
    justify-self: start;
  }
  .grade-review {
    margin: 1rem 0;
    padding: 1rem;
    border: 1px solid #c7d2fe;
    border-radius: 0.625rem;
    background: #eef2ff;
  }
  .verdict-badge {
    border: 2px solid;
    border-radius: 9999px;
    background: white;
    padding: 0.25rem 0.625rem;
    font-size: 0.8125rem;
    font-weight: 700;
  }
  .reveal-actions {
    display: flex;
    gap: 0.75rem;
    margin: 1rem 0;
  }
  .hint-box {
    background: #fffbeb;
    border: 1px solid #fde68a;
    border-radius: 0.5rem;
    padding: 0.75rem 1rem;
    margin: 1rem 0;
  }
  .answer-box {
    border-top: 1px solid #e5e7eb;
    padding-top: 1rem;
    margin-top: 1rem;
  }
  .answer-box h2 {
    font-size: 0.9375rem;
    color: #059669;
  }
  .explanation {
    margin: 1rem 0;
    background: #f9fafb;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    padding: 0.75rem 1rem;
  }
  .links-box {
    margin: 1rem 0;
    font-size: 0.875rem;
  }
  .links-box h3 {
    font-size: 0.8125rem;
    color: #6b7280;
  }
  .links-box a {
    color: #4f46e5;
    overflow-wrap: anywhere;
  }
  .grade-actions {
    margin: 1.5rem 0 0.5rem;
    color: #6b7280;
    font-size: 0.875rem;
  }
  .grade-button {
    width: 3.25rem;
    height: 3.25rem;
    border-radius: 50%;
    border: 2px solid;
    background: white;
    font-size: 1.375rem;
    font-weight: 700;
    cursor: pointer;
  }
  .grade-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  .grade-button.recommended {
    box-shadow: 0 0 0 4px rgb(99 102 241 / 22%);
    transform: scale(1.08);
  }
  .grade-correct,
  .verdict-correct {
    border-color: #059669;
    color: #059669;
  }
  .grade-partial,
  .verdict-partial {
    border-color: #d97706;
    color: #d97706;
  }
  .grade-wrong,
  .verdict-wrong {
    border-color: #dc2626;
    color: #dc2626;
  }
  .standalone-actions {
    margin-top: 1rem;
    padding: 0.75rem;
    background: #ecfdf5;
    border-radius: 0.5rem;
    color: #065f46;
  }
  .question-navigation {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.625rem;
    margin-top: 1.25rem;
  }
  .chat-section {
    border-top: 1px solid #e5e7eb;
    margin-top: 1.5rem;
    padding-top: 1rem;
  }
  .chat-panel {
    margin-top: 0.75rem;
    background: #f9fafb;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    padding: 0.75rem;
  }
  .chat-message {
    margin-bottom: 0.75rem;
  }
  .chat-message.from-user {
    display: flex;
    justify-content: flex-end;
  }
  .chat-message.from-user p {
    background: #eef2ff;
    border-radius: 0.75rem 0.75rem 0 0.75rem;
    padding: 0.5rem 0.875rem;
    margin: 0;
    max-width: 85%;
    white-space: pre-wrap;
  }
  .chat-input-row {
    display: flex;
    gap: 0.5rem;
    align-items: flex-end;
    margin-top: 0.5rem;
  }
  .chat-input-row textarea {
    flex: 1;
    min-height: 9rem;
  }
  .chat-buttons {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }
  .create-card-button {
    color: #5b21b6;
    border-color: #c4b5fd;
    background: #faf5ff;
  }
  .draft-progress {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    color: #5b21b6;
  }
  .draft-spinner {
    width: 0.9rem;
    height: 0.9rem;
    border: 2px solid #ddd6fe;
    border-top-color: #6d28d9;
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  .draft-message {
    font-weight: 700;
  }
  .chat-drafts {
    display: grid;
    gap: 1rem;
    margin-top: 1rem;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  .error-text {
    color: #dc2626;
    font-size: 0.875rem;
  }
  @media (max-width: 640px) {
    .question-card {
      padding: 1rem;
    }
    .question-navigation {
      grid-template-columns: 1fr;
    }
    .chat-input-row {
      flex-direction: column;
      align-items: stretch;
    }
    .chat-buttons {
      flex-direction: row;
      flex-wrap: wrap;
    }
  }
</style>
