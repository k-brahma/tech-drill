<script>
  import MarkdownContent from '$lib/components/common/MarkdownContent.svelte'
  import LegalLinks from '$lib/components/billing/LegalLinks.svelte'

  /** @type {{ title: string, content: string }} */
  let { title, content } = $props()
</script>

<svelte:head><title>{title} | TechDrill</title></svelte:head>

<main class="legal-page">
  <article class="legal-body">
    <MarkdownContent {content} variant="document" />
  </article>
  <LegalLinks />
</main>

<style>
  .legal-page {
    max-width: 800px;
    margin: 0 auto;
    padding: 1.5rem 1rem 4rem;
  }
  .legal-body {
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    padding: 1.5rem;
  }
</style>
