<script>
  import LegalDocument from '$lib/components/billing/LegalDocument.svelte'
  import { t, uiLocale } from '$lib/i18n.js'
  import content from '$lib/content/tokutei.md?raw'
</script>

<LegalDocument title={t($uiLocale, 'legal.tokutei')} {content} />
