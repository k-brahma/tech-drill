/**
 * Markdown 内の ```mermaid コードブロックを図（SVG）へ差し替える。
 *
 * mermaid はバンドルが大きいので、図が実際に存在するときだけ動的 import する。
 * 描画に失敗しても元のコードブロックは残し、注記だけ添える（画面は壊さない）。
 */

/** @type {Promise<any> | null} 一度読み込んだら共有する */
let mermaidPromise = null

let renderSeq = 0

async function loadMermaid() {
  if (!mermaidPromise) {
    mermaidPromise = import('mermaid').then((module) => {
      const mermaid = module.default
      mermaid.initialize({
        startOnLoad: false,
        securityLevel: 'strict',
        theme: 'default',
        fontFamily: 'inherit',
      })
      return mermaid
    })
  }
  return mermaidPromise
}

/**
 * コードブロックが閉じ切っているか（ストリーミング中の未完成コードを弾く）。
 *
 * @param {string} source
 */
export function hasClosedMermaidBlock(source = '') {
  const fences = source.match(/```/g)
  if (!fences || fences.length % 2 !== 0) return false
  return /```mermaid\s/.test(source)
}

/**
 * コンテナ内の mermaid コードブロックを描画する。
 *
 * @param {HTMLElement | null | undefined} container
 * @returns {Promise<number>} 描画した図の数
 */
export async function renderMermaidBlocks(container) {
  if (!container) return 0

  const blocks = Array.from(container.querySelectorAll('pre > code.language-mermaid')).filter(
    (code) => !code.closest('[data-mermaid-done]')
  )
  if (blocks.length === 0) return 0

  let mermaid
  try {
    mermaid = await loadMermaid()
  } catch (error) {
    console.error('mermaid の読み込みに失敗しました:', error)
    return 0
  }

  let rendered = 0
  for (const code of blocks) {
    const pre = code.parentElement
    if (!pre) continue
    const source = code.textContent ?? ''
    const wrapper = document.createElement('div')
    wrapper.className = 'mermaid-figure'
    wrapper.setAttribute('data-mermaid-done', 'true')

    try {
      renderSeq += 1
      const { svg } = await mermaid.render(`mermaid-${Date.now()}-${renderSeq}`, source)
      wrapper.innerHTML = svg
      pre.replaceWith(wrapper)
      rendered += 1
    } catch (error) {
      console.warn('mermaid の描画に失敗しました:', error)
      // 元のコードブロックは残し、注記だけ添える
      const note = document.createElement('p')
      note.className = 'mermaid-error'
      note.textContent = '図を描画できませんでした（コードをそのまま表示しています）'
      pre.setAttribute('data-mermaid-done', 'true')
      pre.insertAdjacentElement('afterend', note)
    }
  }
  return rendered
}
