<script lang="ts">
  import { goto } from '$app/navigation'
  import { page } from '$app/state'
  import { drillService } from '$lib/services/drillService.js'
  import { t, uiLocale } from '$lib/i18n.js'
  import { onMount } from 'svelte'

  type Tag = { id: number; name: string; question_count: number }
  type QuestionStats = {
    correct: number
    partial: number
    wrong: number
    weakness: number | null
    last_answered_at: string | null
  }
  type Question = {
    id: string
    number: number
    title: string
    tags: string[]
    stats: QuestionStats
  }
  type SortOption = 'number' | 'weakness'

  let tags = $state<Tag[]>([])
  let questions = $state<Question[]>([])
  let totalQuestions = $state(0)
  let selectedTag = $state('')
  let query = $state('')
  let sort = $state<SortOption>('number')
  let loading = $state(true)
  let errorMessage = $state('')
  let searchTimer: ReturnType<typeof setTimeout> | undefined
  let requestSequence = 0

  function readFiltersFromUrl() {
    selectedTag = page.url.searchParams.get('tag') ?? ''
    query = page.url.searchParams.get('q') ?? ''
    sort = page.url.searchParams.get('sort') === 'weakness' ? 'weakness' : 'number'
  }

  function buildApiParams() {
    const params: { tag_id?: number; q?: string; sort: SortOption } = { sort }
    if (selectedTag) params.tag_id = Number(selectedTag)
    if (query.trim()) params.q = query.trim()
    return params
  }

  async function loadQuestions() {
    const sequence = ++requestSequence
    loading = true
    errorMessage = ''
    try {
      const result = (await drillService.getQuestions(buildApiParams())) as Question[]
      if (sequence === requestSequence) questions = result
    } catch (error) {
      console.error('Failed to load question list:', error)
      if (sequence === requestSequence) errorMessage = t($uiLocale, 'questionList.loadFailed')
    } finally {
      if (sequence === requestSequence) loading = false
    }
  }

  async function syncUrlAndLoad() {
    const params = new URLSearchParams()
    if (selectedTag) params.set('tag', selectedTag)
    if (query.trim()) params.set('q', query.trim())
    params.set('sort', sort)
    await goto(`/questions?${params.toString()}`, {
      replaceState: true,
      keepFocus: true,
      noScroll: true,
    })
    await loadQuestions()
  }

  function selectTag(tagId: string) {
    selectedTag = tagId
    void syncUrlAndLoad()
  }

  function selectSort(nextSort: SortOption) {
    sort = nextSort
    void syncUrlAndLoad()
  }

  function handleSearchInput() {
    if (searchTimer) clearTimeout(searchTimer)
    searchTimer = setTimeout(() => void syncUrlAndLoad(), 300)
  }

  function weaknessLabel(weakness: number | null) {
    return weakness === null
      ? t($uiLocale, 'questionList.unanswered')
      : `${Math.round(weakness * 100)}%`
  }

  onMount(() => {
    let active = true
    readFiltersFromUrl()

    void (async () => {
      loading = true
      errorMessage = ''
      try {
        const [loadedTags, allQuestions] = await Promise.all([
          drillService.getTags() as Promise<Tag[]>,
          drillService.getQuestions({ sort: 'number' }) as Promise<Question[]>,
        ])
        if (!active) return
        tags = loadedTags
        totalQuestions = allQuestions.length

        if (!selectedTag && !query.trim() && sort === 'number') {
          questions = allQuestions
          await syncUrlAndLoad()
        } else {
          await loadQuestions()
        }
      } catch (error) {
        console.error('Failed to initialize question list:', error)
        if (active) {
          errorMessage = t($uiLocale, 'questionList.loadFailed')
          loading = false
        }
      }
    })()

    return () => {
      active = false
      if (searchTimer) clearTimeout(searchTimer)
    }
  })
</script>

<svelte:head><title>{t($uiLocale, 'questionList.pageTitle')} | TechDrill</title></svelte:head>

<main class="question-list-page">
  <header class="page-header">
    <h1>{t($uiLocale, 'questionList.heading')}</h1>
  </header>

  <section class="filters" aria-label={t($uiLocale, 'questionList.heading')}>
    <div class="tag-filter" aria-label={t($uiLocale, 'questions.tags')}>
      <button
        type="button"
        class:active={!selectedTag}
        aria-pressed={!selectedTag}
        onclick={() => selectTag('')}
      >
        {t($uiLocale, 'questionList.allTags')}
        {totalQuestions}{t($uiLocale, 'drill.questionUnit')}
      </button>
      {#each tags as tag (tag.id)}
        <button
          type="button"
          class:active={selectedTag === String(tag.id)}
          aria-pressed={selectedTag === String(tag.id)}
          onclick={() => selectTag(String(tag.id))}
        >
          {t($uiLocale, 'questionList.tagCount', { name: tag.name, count: tag.question_count })}
        </button>
      {/each}
    </div>

    <div class="filter-controls">
      <label class="search-control">
        <span>{t($uiLocale, 'questionList.titleSearch')}</span>
        <input
          type="search"
          bind:value={query}
          oninput={handleSearchInput}
          placeholder={t($uiLocale, 'questionList.searchPlaceholder')}
        />
      </label>

      <div class="sort-control">
        <span>{t($uiLocale, 'questionList.sortLabel')}</span>
        <div class="sort-toggle">
          <button
            type="button"
            class:active={sort === 'number'}
            aria-pressed={sort === 'number'}
            onclick={() => selectSort('number')}>{t($uiLocale, 'questionList.sortNumber')}</button
          >
          <button
            type="button"
            class:active={sort === 'weakness'}
            aria-pressed={sort === 'weakness'}
            onclick={() => selectSort('weakness')}
            >{t($uiLocale, 'questionList.sortWeakness')}</button
          >
        </div>
      </div>
    </div>
  </section>

  {#if errorMessage}
    <p class="status-message error" role="alert">{errorMessage}</p>
  {:else}
    <p class="result-count">
      {t($uiLocale, 'questionList.count', { total: totalQuestions, shown: questions.length })}
    </p>

    {#if loading}
      <p class="status-message">{t($uiLocale, 'questionList.loading')}</p>
    {:else if !questions.length}
      <p class="status-message">{t($uiLocale, 'questionList.empty')}</p>
    {:else}
      <div class="question-list">
        {#each questions as question (question.id)}
          <article class="question-row" aria-label={`Q${question.number} ${question.title}`}>
            <div class="question-main">
              <span class="question-number">Q{question.number}</span>
              <h2>{question.title}</h2>
              <div class="question-tags" aria-label={t($uiLocale, 'questions.tags')}>
                {#each question.tags as tag (tag)}<span class="tag-badge">{tag}</span>{/each}
              </div>
            </div>

            <div class="question-stats">
              <span class="rating-summary" aria-label={t($uiLocale, 'questionList.ratingSummary')}>
                ○{question.stats.correct} △{question.stats.partial} ×{question.stats.wrong}
              </span>
              <span
                class="weakness"
                class:needs-review={question.stats.weakness !== null &&
                  question.stats.weakness > 0.25}
              >
                {t($uiLocale, 'questionList.weakness')}: {weaknessLabel(question.stats.weakness)}
              </span>
            </div>

            <div class="question-actions">
              <a class="ui-btn ui-btn-primary" href={`/drill/${question.number}`}>
                {t($uiLocale, 'questionList.solve')}
              </a>
              <a class="ui-btn ui-btn-secondary" href={`/questions/${question.number}`}>
                {t($uiLocale, 'questionList.explanation')}
              </a>
            </div>
          </article>
        {/each}
      </div>
    {/if}
  {/if}
</main>

<style>
  .question-list-page {
    width: min(1120px, calc(100% - 2rem));
    margin: 0 auto;
    padding: 2.25rem 0 4rem;
  }

  .page-header h1 {
    margin: 0 0 1.5rem;
    color: #111827;
    font-size: clamp(1.7rem, 4vw, 2.25rem);
  }

  .filters {
    display: grid;
    gap: 1.25rem;
    padding: 1.25rem;
    border: 1px solid #e5e7eb;
    border-radius: 0.85rem;
    background: #fff;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
  }

  .tag-filter {
    display: flex;
    flex-wrap: wrap;
    gap: 0.55rem;
  }

  .tag-filter button,
  .sort-toggle button {
    border: 1px solid #d1d5db;
    background: #fff;
    color: #374151;
    cursor: pointer;
    font: inherit;
    font-size: 0.875rem;
    font-weight: 600;
  }

  .tag-filter button {
    padding: 0.45rem 0.8rem;
    border-radius: 999px;
  }

  .tag-filter button:hover,
  .sort-toggle button:hover {
    border-color: #818cf8;
    color: #4338ca;
  }

  .tag-filter button.active,
  .sort-toggle button.active {
    border-color: #4f46e5;
    background: #eef2ff;
    color: #4338ca;
  }

  .filter-controls {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: 1rem;
  }

  .search-control,
  .sort-control {
    display: grid;
    gap: 0.45rem;
    color: #374151;
    font-size: 0.85rem;
    font-weight: 600;
  }

  .search-control input {
    width: 100%;
    min-width: 0;
    padding: 0.7rem 0.8rem;
    border: 1px solid #d1d5db;
    border-radius: 0.5rem;
    font: inherit;
  }

  .search-control input:focus {
    border-color: #6366f1;
    outline: 3px solid #e0e7ff;
  }

  .sort-toggle {
    display: flex;
  }

  .sort-toggle button {
    padding: 0.7rem 0.85rem;
  }

  .sort-toggle button:first-child {
    border-radius: 0.5rem 0 0 0.5rem;
  }

  .sort-toggle button:last-child {
    margin-left: -1px;
    border-radius: 0 0.5rem 0.5rem 0;
  }

  .result-count {
    margin: 1.25rem 0 0.75rem;
    color: #4b5563;
    font-size: 0.9rem;
  }

  .question-list {
    overflow: hidden;
    border: 1px solid #e5e7eb;
    border-radius: 0.85rem;
    background: #fff;
  }

  .question-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto;
    align-items: center;
    gap: 1.25rem;
    padding: 1.15rem 1.25rem;
    border-bottom: 1px solid #e5e7eb;
  }

  .question-row:last-child {
    border-bottom: 0;
  }

  .question-main {
    min-width: 0;
  }

  .question-number {
    color: #4f46e5;
    font-size: 0.82rem;
    font-weight: 700;
  }

  .question-main h2 {
    margin: 0.2rem 0 0.55rem;
    overflow-wrap: anywhere;
    color: #111827;
    font-size: 1.05rem;
  }

  .question-tags {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .tag-badge {
    display: inline-flex;
    padding: 0.2rem 0.55rem;
    border: 1px solid #c7d2fe;
    border-radius: 999px;
    background: #eef2ff;
    color: #4338ca;
    font-size: 0.75rem;
    font-weight: 600;
  }

  .question-stats {
    display: grid;
    min-width: 9rem;
    gap: 0.35rem;
    color: #4b5563;
    font-size: 0.86rem;
    white-space: nowrap;
  }

  .rating-summary {
    font-weight: 650;
  }

  .weakness.needs-review {
    color: #b45309;
    font-weight: 700;
  }

  .question-actions {
    display: flex;
    gap: 0.5rem;
  }

  .status-message {
    margin: 1rem 0 0;
    padding: 2.5rem 1rem;
    border: 1px dashed #d1d5db;
    border-radius: 0.85rem;
    background: #fff;
    color: #6b7280;
    text-align: center;
  }

  .status-message.error {
    border-color: #fecaca;
    background: #fef2f2;
    color: #b91c1c;
  }

  @media (max-width: 760px) {
    .question-list-page {
      width: min(100% - 1rem, 1120px);
      padding-top: 1.25rem;
    }

    .filters {
      padding: 1rem;
    }

    .filter-controls {
      grid-template-columns: minmax(0, 1fr);
    }

    .sort-toggle,
    .sort-toggle button {
      width: 100%;
    }

    .question-list {
      display: grid;
      gap: 0.75rem;
      overflow: visible;
      border: 0;
      background: transparent;
    }

    .question-row {
      grid-template-columns: minmax(0, 1fr);
      gap: 0.9rem;
      border: 1px solid #e5e7eb;
      border-radius: 0.75rem;
      background: #fff;
    }

    .question-row:last-child {
      border-bottom: 1px solid #e5e7eb;
    }

    .question-stats {
      min-width: 0;
    }

    .question-actions {
      flex-wrap: wrap;
    }

    .question-actions a {
      flex: 1 1 7rem;
    }
  }
</style>
