<script>
  import { goto } from '$app/navigation'
  import { onMount } from 'svelte'
  import ErrorMessage from '$lib/components/common/ErrorMessage.svelte'
  import { drillService } from '$lib/services/drillService.js'
  import { t, uiLocale } from '$lib/i18n.js'

  /** @typedef {{ id: number, name: string, question_count: number }} Tag */

  let tags = $state(/** @type {Tag[]} */ ([]))
  let tagId = $state(/** @type {number | null} */ (null))
  let mode = $state(/** @type {'endless' | 'set'} */ ('endless'))
  let setSize = $state(10)
  let weakOnly = $state(false)
  let loading = $state(false)
  let errorMessage = $state('')

  onMount(async () => {
    try {
      tags = await drillService.getTags()
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'drill.loadTagsFailed')
    }
  })

  async function startDrill() {
    errorMessage = ''
    loading = true
    try {
      const session = await drillService.startSession({
        mode,
        tagId,
        weakOnly,
        setSize: mode === 'set' ? setSize : null,
      })
      const data = await drillService.getSessionNext(session.id)
      if (!data.question) {
        await drillService.completeSession(session.id)
        await goto(`/drill/result/${session.id}`)
        return
      }
      await goto(`/drill/${data.question.number}?session=${encodeURIComponent(session.id)}`)
    } catch (error) {
      console.error(error)
      errorMessage = t($uiLocale, 'drill.startFailed')
    } finally {
      loading = false
    }
  }
</script>

<svelte:head>
  <title>{t($uiLocale, 'drill.pageTitle')} | TechDrill</title>
</svelte:head>

<main class="drill-page">
  {#if errorMessage}<ErrorMessage error={errorMessage} />{/if}

  <section class="setup-card">
    <h1 class="page-title">{t($uiLocale, 'drill.startHeading')}</h1>

    <div class="field">
      <span class="field-label">{t($uiLocale, 'drill.category')}</span>
      <div class="choice-row">
        <button class="chip" class:selected={tagId === null} onclick={() => (tagId = null)}>
          {t($uiLocale, 'drill.allCategories')}
        </button>
        {#each tags as tag (tag.id)}
          <button class="chip" class:selected={tagId === tag.id} onclick={() => (tagId = tag.id)}>
            {tag.name}（{tag.question_count}）
          </button>
        {/each}
      </div>
    </div>

    <div class="field">
      <span class="field-label">{t($uiLocale, 'drill.mode')}</span>
      <div class="choice-row">
        <button class="chip" class:selected={mode === 'endless'} onclick={() => (mode = 'endless')}>
          {t($uiLocale, 'drill.endless')}
        </button>
        <button class="chip" class:selected={mode === 'set'} onclick={() => (mode = 'set')}>
          {t($uiLocale, 'drill.set')}
        </button>
        {#if mode === 'set'}
          <select class="set-size" bind:value={setSize} aria-label={t($uiLocale, 'drill.setSize')}>
            <option value={5}>5{t($uiLocale, 'drill.questionUnit')}</option>
            <option value={10}>10{t($uiLocale, 'drill.questionUnit')}</option>
            <option value={20}>20{t($uiLocale, 'drill.questionUnit')}</option>
          </select>
        {/if}
      </div>
    </div>

    <div class="field">
      <label class="weak-toggle">
        <input type="checkbox" bind:checked={weakOnly} />
        {t($uiLocale, 'drill.weakOnly')}
      </label>
    </div>

    <button class="ui-btn ui-btn-primary start-button" onclick={startDrill} disabled={loading}>
      {loading ? t($uiLocale, 'drill.preparing') : t($uiLocale, 'drill.start')}
    </button>
  </section>
</main>

<style>
  .drill-page {
    max-width: 760px;
    margin: 0 auto;
    padding: 1.5rem 1rem 4rem;
  }
  .setup-card {
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 0.75rem;
    padding: 1.5rem;
    box-shadow: 0 1px 3px rgb(0 0 0 / 6%);
  }
  .page-title {
    font-size: 1.375rem;
    font-weight: 700;
    color: #111827;
    margin: 0 0 1.25rem;
  }
  .field {
    margin-bottom: 1.25rem;
  }
  .field-label {
    display: block;
    font-size: 0.8125rem;
    font-weight: 600;
    color: #6b7280;
    margin-bottom: 0.5rem;
  }
  .choice-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    align-items: center;
  }
  .chip {
    padding: 0.4rem 0.9rem;
    border: 1px solid #d1d5db;
    border-radius: 9999px;
    background: white;
    color: #374151;
    font-size: 0.875rem;
    cursor: pointer;
  }
  .chip:hover {
    background: #f3f4f6;
  }
  .chip.selected {
    background: #eef2ff;
    border-color: #4f46e5;
    color: #4f46e5;
    font-weight: 600;
  }
  .set-size {
    padding: 0.4rem 0.5rem;
    border: 1px solid #d1d5db;
    border-radius: 0.375rem;
    font-size: 0.875rem;
  }
  .weak-toggle {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.9375rem;
    color: #374151;
    cursor: pointer;
  }
  .start-button {
    width: 100%;
    padding: 0.75rem;
    font-size: 1rem;
  }
</style>
