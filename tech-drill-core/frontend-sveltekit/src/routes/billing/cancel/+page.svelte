<script>
  import { t, uiLocale } from '$lib/i18n.js'
</script>

<svelte:head><title>{t($uiLocale, 'billing.cancelTitle')} | TechDrill</title></svelte:head>

<main class="result-page">
  <h1>{t($uiLocale, 'billing.cancelTitle')}</h1>
  <p>{t($uiLocale, 'billing.cancelMessage')}</p>
  <a class="ui-btn ui-btn-primary" href="/billing">{t($uiLocale, 'billing.backToBilling')}</a>
</main>

<style>
  .result-page {
    max-width: 560px;
    margin: 3rem auto;
    padding: 2rem 1rem;
    text-align: center;
  }
  h1 {
    font-size: 1.375rem;
    color: #111827;
    margin: 0 0 0.75rem;
  }
  p {
    color: #4b5563;
    line-height: 1.6;
    margin-bottom: 1.5rem;
  }
</style>
