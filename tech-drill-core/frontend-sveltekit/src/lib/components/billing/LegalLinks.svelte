<script>
  import { t, uiLocale } from '$lib/i18n.js'
</script>

<nav class="legal-links" aria-label={t($uiLocale, 'billing.legalLinksLabel')}>
  <a href="/terms">{t($uiLocale, 'legal.terms')}</a>
  <a href="/privacy">{t($uiLocale, 'legal.privacy')}</a>
  <a href="/tokutei">{t($uiLocale, 'legal.tokutei')}</a>
</nav>

<style>
  .legal-links {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 1rem;
    margin-top: 1.5rem;
    font-size: 0.8125rem;
  }
  .legal-links a {
    color: #6b7280;
  }
</style>
