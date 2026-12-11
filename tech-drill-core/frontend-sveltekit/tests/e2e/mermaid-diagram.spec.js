import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const questionId = '44444444-4444-4444-8444-444444444444'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const VALID_DIAGRAM = ['```mermaid', 'flowchart LR', '    A["入力"] --> B["処理"]', '```'].join('\n')

const BROKEN_DIAGRAM = ['```mermaid', 'flowchart LR', '    A[壊れた -->', '```'].join('\n')

/**
 * 解説に mermaid を含むカードを開く（AI 相談ログ・採点履歴は空）。
 *
 * @param {import('@playwright/test').Page} page
 * @param {import('@playwright/test').BrowserContext} context
 * @param {string} explanation
 */
async function openQuestionWithExplanation(page, context, explanation) {
  await setupAuthenticatedApi(page, context, async (route) => {
    const path = new URL(route.request().url()).pathname

    if (path === '/api/drill/questions/by-number/7/') {
      return json(route, {
        id: questionId,
        number: 7,
        title: '図つきカード',
        question_text: '問いの本文',
        hint_text: '',
        answer_text: '答えの本文',
        explanation_text: explanation,
        tags: [],
        links: [],
        locally_edited_at: null,
      })
    }
    if (path === `/api/drill/questions/${questionId}/reviews/`) return json(route, [])
    if (path === `/api/drill/questions/${questionId}/thread/`) {
      return json(route, { id: questionId, question_id: questionId, messages: [] })
    }

    return json(route, {}, 404)
  })

  await page.goto('/questions/7')
  await expect(page.getByText('答えの本文')).toBeVisible()
}

test('解説の mermaid コードブロックが図として描画される', async ({ page, context }) => {
  await openQuestionWithExplanation(page, context, `解説です。\n\n${VALID_DIAGRAM}`)

  const figure = page.locator('.mermaid-figure svg').first()
  await expect(figure).toBeVisible()
  // 元のコードブロックは図に置き換わっている
  await expect(page.locator('code.language-mermaid')).toHaveCount(0)
})

test('壊れた mermaid でもページは壊れず、コードと注記が残る', async ({ page, context }) => {
  await openQuestionWithExplanation(page, context, `解説です。\n\n${BROKEN_DIAGRAM}`)

  await expect(page.getByText('図を描画できませんでした（コードをそのまま表示しています）')).toBeVisible()
  // 元のコードブロックは消さない
  await expect(page.locator('code.language-mermaid')).toHaveCount(1)
  // 本文は引き続き読める
  await expect(page.getByText('答えの本文')).toBeVisible()
})

test('図が横に長くてもページ本体は横スクロールしない', async ({ page, context }) => {
  const wide = [
    '```mermaid',
    'flowchart LR',
    '    A["とても長いラベルその1"] --> B["とても長いラベルその2"]',
    '    B --> C["とても長いラベルその3"]',
    '    C --> D["とても長いラベルその4"]',
    '    D --> E["とても長いラベルその5"]',
    '```',
  ].join('\n')
  await page.setViewportSize({ width: 390, height: 900 })
  await openQuestionWithExplanation(page, context, wide)

  await expect(page.locator('.mermaid-figure svg').first()).toBeVisible()
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  )
  expect(overflow).toBeLessThanOrEqual(1)
})
