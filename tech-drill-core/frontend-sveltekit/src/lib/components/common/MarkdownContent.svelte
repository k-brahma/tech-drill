<script lang="ts">
  import { renderMarkdown } from '$lib/utils/markdown.js'
  import { hasClosedMermaidBlock, renderMermaidBlocks } from '$lib/utils/mermaid.js'

  type MarkdownVariant = 'bubble' | 'bubbleCompact' | 'surface' | 'editor' | 'detail' | 'document'

  let {
    content = '',
    html = '',
    variant = 'surface' as MarkdownVariant,
    containerClass = '',
    style = '',
    allowFloatWrap = false,
    deferDiagrams = false,
  }: {
    content?: string
    html?: string
    variant?: MarkdownVariant
    containerClass?: string
    style?: string
    allowFloatWrap?: boolean
    /** SSE 受信中など、本文が未完成のあいだ図の描画を見送る */
    deferDiagrams?: boolean
  } = $props()

  const resolvedHtml = $derived(html || renderMarkdown(content))
  const className = $derived(
    ['markdown-content', `variant-${variant}`, allowFloatWrap && 'allow-float-wrap', containerClass]
      .filter(Boolean)
      .join(' ')
  )

  let container = $state<HTMLElement | null>(null)

  // 本文が変わるたびに描き直す。未完成のコードブロックは mermaid が必ず
  // 構文エラーにするため、閉じ切っているものだけを対象にする。
  $effect(() => {
    const source = content || ''
    const target = container
    void resolvedHtml
    if (!target || deferDiagrams) return
    if (!hasClosedMermaidBlock(source) && !target.querySelector('code.language-mermaid')) return
    void renderMermaidBlocks(target)
  })
</script>

<div bind:this={container} class={className} {style}>
  {@html resolvedHtml}
</div>

<style>
  .markdown-content {
    --md-font-size: 0.9375rem;
    --md-line-height: 1.7;
    --md-text: #374151;
    --md-heading-color: #111827;
    --md-strong-color: var(--md-heading-color);
    --md-link-color: #2563eb;
    --md-link-hover-color: #1d4ed8;
    --md-h1-size: 1.25rem;
    --md-h2-size: 1.125rem;
    --md-h3-size: 1rem;
    --md-h4-size: 0.95rem;
    --md-h5-size: 0.9rem;
    --md-h6-size: 0.875rem;
    --md-heading-margin-top: 1rem;
    --md-heading-margin-bottom: 0.5rem;
    --md-paragraph-margin-bottom: 0.75rem;
    --md-list-margin-bottom: 0.75rem;
    --md-list-padding-left: 1.35rem;
    --md-list-item-margin: 0.25rem;
    --md-inline-code-bg: #f1f5f9;
    --md-inline-code-color: inherit;
    --md-inline-code-padding: 0.125rem 0.35rem;
    --md-inline-code-radius: 0.25rem;
    --md-pre-bg: #0f172a;
    --md-pre-color: #f8fafc;
    --md-pre-padding: 1rem 1.1rem;
    --md-pre-radius: 0.75rem;
    --md-blockquote-border: #cbd5e1;
    --md-blockquote-bg: #f8fafc;
    --md-blockquote-color: #475569;
    --md-blockquote-padding: 0.55rem 1rem;
    --md-blockquote-radius: 0 0.5rem 0.5rem 0;
    --md-hr-color: #e5e7eb;
    --md-table-border: #cbd5e1;
    --md-table-head-bg: #eff6ff;
    --md-table-head-color: #0f172a;
    --md-table-cell-padding: 0.65rem 0.8rem;
    color: var(--md-text);
    font-size: var(--md-font-size);
    line-height: var(--md-line-height);
    word-break: break-word;
    overflow-x: auto;
  }

  .markdown-content.allow-float-wrap {
    overflow-x: visible;
  }

  .markdown-content :global(h1),
  .markdown-content :global(h2),
  .markdown-content :global(h3),
  .markdown-content :global(h4),
  .markdown-content :global(h5),
  .markdown-content :global(h6) {
    margin: var(--md-heading-margin-top) 0 var(--md-heading-margin-bottom);
    color: var(--md-heading-color);
    font-weight: 700;
    line-height: 1.35;
  }

  .markdown-content :global(h1) {
    font-size: var(--md-h1-size);
  }

  .markdown-content :global(h2) {
    font-size: var(--md-h2-size);
  }

  .markdown-content :global(h3) {
    font-size: var(--md-h3-size);
  }

  .markdown-content :global(h4) {
    font-size: var(--md-h4-size);
  }

  .markdown-content :global(h5) {
    font-size: var(--md-h5-size);
  }

  .markdown-content :global(h6) {
    font-size: var(--md-h6-size);
  }

  .markdown-content :global(h1:first-child),
  .markdown-content :global(h2:first-child),
  .markdown-content :global(h3:first-child),
  .markdown-content :global(h4:first-child),
  .markdown-content :global(h5:first-child),
  .markdown-content :global(h6:first-child),
  .markdown-content :global(p:first-child),
  .markdown-content :global(ul:first-child),
  .markdown-content :global(ol:first-child),
  .markdown-content :global(pre:first-child),
  .markdown-content :global(blockquote:first-child),
  .markdown-content :global(table:first-child),
  .markdown-content :global(hr:first-child) {
    margin-top: 0;
  }

  .markdown-content :global(p) {
    margin: 0 0 var(--md-paragraph-margin-bottom);
  }

  .markdown-content :global(p:last-child),
  .markdown-content :global(ul:last-child),
  .markdown-content :global(ol:last-child),
  .markdown-content :global(pre:last-child),
  .markdown-content :global(blockquote:last-child),
  .markdown-content :global(table:last-child),
  .markdown-content :global(hr:last-child) {
    margin-bottom: 0;
  }

  .markdown-content :global(ul),
  .markdown-content :global(ol) {
    margin: 0 0 var(--md-list-margin-bottom);
    padding-left: var(--md-list-padding-left);
  }

  .markdown-content :global(li) {
    margin: var(--md-list-item-margin) 0;
  }

  .markdown-content :global(a) {
    color: var(--md-link-color);
    text-decoration: none;
    font-weight: 500;
  }

  .markdown-content :global(a:hover) {
    color: var(--md-link-hover-color);
  }

  .markdown-content :global(strong) {
    color: var(--md-strong-color);
    font-weight: 600;
  }

  .markdown-content :global(em) {
    font-style: italic;
  }

  .markdown-content :global(hr) {
    margin: 1.5rem 0;
    border: 0;
    border-top: 1px solid var(--md-hr-color);
  }

  /* Mermaid 図。横に長い図でもページ本体を横スクロールさせない */
  .markdown-content :global(.mermaid-figure) {
    margin: 0.9rem 0;
    padding: 0.75rem;
    background: #fff;
    border: 1px solid #e5e7eb;
    border-radius: 0.5rem;
    overflow-x: auto;
    max-width: 100%;
  }

  .markdown-content :global(.mermaid-figure svg) {
    max-width: 100%;
    height: auto;
    display: block;
    margin: 0 auto;
  }

  .markdown-content :global(.mermaid-error) {
    margin: 0.35rem 0 0.9rem;
    font-size: 0.8125rem;
    color: #b45309;
  }

  .markdown-content :global(blockquote) {
    margin: 0 0 0.9rem;
    padding: var(--md-blockquote-padding);
    border-left: 4px solid var(--md-blockquote-border);
    background: var(--md-blockquote-bg);
    color: var(--md-blockquote-color);
    border-radius: var(--md-blockquote-radius);
  }

  .markdown-content :global(code) {
    padding: var(--md-inline-code-padding);
    border-radius: var(--md-inline-code-radius);
    background: var(--md-inline-code-bg);
    color: var(--md-inline-code-color);
    font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
    font-size: 0.875em;
  }

  .markdown-content :global(pre) {
    margin: 0 0 0.9rem;
    padding: var(--md-pre-padding);
    border-radius: var(--md-pre-radius);
    background: var(--md-pre-bg);
    color: var(--md-pre-color);
    overflow-x: auto;
  }

  .markdown-content :global(pre code) {
    padding: 0;
    border-radius: 0;
    background: transparent;
    color: inherit;
  }

  .markdown-content :global(table) {
    width: 100%;
    margin: 0 0 1rem;
    border-collapse: collapse;
    border: 1px solid var(--md-table-border);
    background: white;
  }

  .markdown-content :global(th),
  .markdown-content :global(td) {
    padding: var(--md-table-cell-padding);
    border: 1px solid var(--md-table-border);
    text-align: left;
    vertical-align: top;
  }

  .markdown-content :global(th) {
    background: var(--md-table-head-bg);
    color: var(--md-table-head-color);
    font-weight: 700;
  }

  .markdown-content :global(img) {
    max-width: 100%;
    height: auto;
    border-radius: 0.75rem;
  }

  .variant-bubble {
    --md-font-size: 0.95rem;
    --md-line-height: 1.6;
    --md-h1-size: 1.1rem;
    --md-h2-size: 1rem;
    --md-h3-size: 0.95rem;
    --md-heading-margin-top: 0.95rem;
    --md-heading-margin-bottom: 0.45rem;
    --md-paragraph-margin-bottom: 0.5rem;
    --md-list-margin-bottom: 0.5rem;
    --md-list-padding-left: 1.25rem;
    --md-inline-code-bg: rgba(37, 99, 235, 0.08);
    --md-pre-bg: #1f2937;
    --md-pre-padding: 1rem;
    --md-pre-radius: 0.375rem;
    --md-blockquote-border: #6b7280;
    --md-blockquote-bg: #f3f4f6;
    --md-blockquote-color: #374151;
  }

  .variant-bubbleCompact {
    --md-font-size: 0.875rem;
    --md-line-height: 1.55;
    --md-h1-size: 1.05rem;
    --md-h2-size: 0.98rem;
    --md-h3-size: 0.9rem;
    --md-heading-margin-top: 0.75rem;
    --md-heading-margin-bottom: 0.25rem;
    --md-paragraph-margin-bottom: 0.5rem;
    --md-list-margin-bottom: 0.5rem;
    --md-list-padding-left: 1.25rem;
    --md-inline-code-bg: #f1f5f9;
    --md-pre-bg: #f1f5f9;
    --md-pre-color: #111827;
    --md-pre-padding: 0.75rem;
    --md-pre-radius: 0.375rem;
  }

  .variant-surface {
    --md-font-size: 0.9375rem;
    --md-line-height: 1.7;
  }

  .variant-editor {
    --md-font-size: 0.9rem;
    --md-line-height: 1.6;
    --md-h1-size: 1.2rem;
    --md-h2-size: 1.1rem;
    --md-h3-size: 1rem;
  }

  .variant-detail {
    --md-font-size: 1rem;
    --md-line-height: 1.75;
    --md-heading-color: #0f172a;
    --md-h1-size: 1.45rem;
    --md-h2-size: 1.25rem;
    --md-h3-size: 1.1rem;
    --md-paragraph-margin-bottom: 0.8rem;
    --md-list-margin-bottom: 0.8rem;
    --md-list-padding-left: 1.35rem;
    --md-pre-radius: 0.9rem;
    --md-pre-padding: 1rem 1.1rem;
  }

  .variant-document {
    --md-font-size: 1rem;
    --md-line-height: 1.75;
    --md-text: #4b5563;
    --md-heading-color: #111827;
    --md-strong-color: #374151;
    --md-link-color: #4f46e5;
    --md-link-hover-color: #4338ca;
    --md-h1-size: 2.25rem;
    --md-h2-size: 1.5rem;
    --md-h3-size: 1.125rem;
    --md-heading-margin-top: 1.5rem;
    --md-heading-margin-bottom: 0.75rem;
    --md-paragraph-margin-bottom: 1rem;
    --md-list-margin-bottom: 1rem;
    --md-list-padding-left: 1.5rem;
  }

  .variant-document :global(h1) {
    font-weight: 800;
    margin-bottom: 1rem;
  }

  .variant-document :global(h2) {
    margin-top: 2rem;
    margin-bottom: 1rem;
    padding-top: 1rem;
    border-top: 1px solid #e5e7eb;
  }

  .variant-document :global(h2:first-of-type) {
    padding-top: 0;
    border-top: none;
  }

  .variant-document :global(h3) {
    color: #374151;
    font-weight: 600;
  }

  .variant-document :global(a) {
    text-decoration: underline;
  }

  @media (max-width: 640px) {
    .variant-document {
      --md-h1-size: 1.875rem;
      --md-h2-size: 1.25rem;
    }
  }
</style>
