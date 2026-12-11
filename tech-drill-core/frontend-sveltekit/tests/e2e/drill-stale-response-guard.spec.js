import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const firstQuestionId = '22222222-2222-4222-8222-222222222222'
const secondQuestionId = '44444444-4444-4444-8444-444444444444'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

function questionBody(id, number, title) {
  return {
    id,
    number,
    title,
    question_text: `${title}の本文`,
    hint_text: '',
    answer_text: '答えの本文',
    explanation_text: '',
    tags: [],
    links: [],
  }
}

/**
 * 2 問ぶんの出題 API をモックする。extraHandler が true を返したリクエストは処理済みとみなす。
 *
 * @param {import('@playwright/test').Page} page
 * @param {import('@playwright/test').BrowserContext} context
 * @param {(route: import('@playwright/test').Route, path: string) => Promise<boolean>} extraHandler
 */
async function mockTwoQuestions(page, context, extraHandler) {
  await setupAuthenticatedApi(page, context, async (route) => {
    const path = new URL(route.request().url()).pathname

    if (await extraHandler(route, path)) return
    if (path === '/api/drill/questions/by-number/1/') {
      return json(route, questionBody(firstQuestionId, 1, '一問目'))
    }
    if (path === '/api/drill/questions/by-number/2/') {
      return json(route, questionBody(secondQuestionId, 2, '二問目'))
    }
    if (path === '/api/drill/questions/adjacent/') {
      return json(route, { question: { id: secondQuestionId, number: 2 }, message: '' })
    }
    return json(route, {}, 404)
  })
}

test.describe('Drill stale response guard', () => {
  test('does not show the grading result of the previous question after moving on', async ({
    page,
    context,
  }) => {
    let releaseGrade = () => {}
    const gradeReleased = new Promise((resolve) => (releaseGrade = resolve))
    let gradeRequested = () => {}
    const gradeStarted = new Promise((resolve) => (gradeRequested = resolve))

    await mockTwoQuestions(page, context, async (route, path) => {
      if (path !== `/api/drill/questions/${firstQuestionId}/grade/`) return false
      gradeRequested()
      await gradeReleased
      await json(route, {
        review_id: 1,
        verdict: 'correct',
        score: 90,
        feedback: '一問目への講評です。',
      })
      return true
    })

    await page.goto('/drill/1')
    await page.getByLabel('自分の回答').fill('一問目への回答')
    await page.getByRole('button', { name: 'AI に採点してもらう' }).click()
    await gradeStarted

    await page.getByRole('button', { name: '次へ', exact: true }).click()
    await expect(page).toHaveURL(/\/drill\/2$/)
    await expect(page.getByText('二問目の本文')).toBeVisible()

    const gradeResponse = page.waitForResponse(`**/api/drill/questions/${firstQuestionId}/grade/`)
    releaseGrade()
    await gradeResponse

    await expect(page.getByRole('region', { name: 'AI 採点結果' })).toHaveCount(0)
    await expect(page.getByText('一問目への講評です。')).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'AI に採点してもらう' })).toBeVisible()
  })

  test('shows an error when the chat stream ends without a done event', async ({
    page,
    context,
  }) => {
    await mockTwoQuestions(page, context, async (route, path) => {
      if (path === `/api/drill/questions/${firstQuestionId}/thread/`) {
        await json(route, { id: 't1', question_id: firstQuestionId, messages: [] })
        return true
      }
      if (path === `/api/drill/questions/${firstQuestionId}/chat/`) {
        await route.fulfill({
          status: 200,
          contentType: 'text/event-stream',
          headers: { 'Cache-Control': 'no-cache' },
          body: 'data: {"delta":"途中までの応答"}\n\n',
        })
        return true
      }
      return false
    })

    await page.goto('/drill/1')
    await page.getByRole('button', { name: 'この問題について AI に相談する' }).click()
    await page.getByPlaceholder('質問を入力（Ctrl+Enter で送信）').fill('詳しく教えて')
    await page.getByRole('button', { name: '送信', exact: true }).click()

    await expect(page.getByText('応答が途中で終わりました。')).toBeVisible()
    await expect(page.getByPlaceholder('質問を入力（Ctrl+Enter で送信）')).toBeEnabled()
  })

  test('shows an error and leaves the sending state when the chat request fails to start', async ({
    page,
    context,
  }) => {
    await mockTwoQuestions(page, context, async (route, path) => {
      if (path === `/api/drill/questions/${firstQuestionId}/thread/`) {
        await json(route, { id: 't1', question_id: firstQuestionId, messages: [] })
        return true
      }
      if (path === `/api/drill/questions/${firstQuestionId}/chat/`) {
        await route.abort('failed')
        return true
      }
      return false
    })

    await page.goto('/drill/1')
    await page.getByRole('button', { name: 'この問題について AI に相談する' }).click()
    await page.getByPlaceholder('質問を入力（Ctrl+Enter で送信）').fill('詳しく教えて')
    await page.getByRole('button', { name: '送信', exact: true }).click()

    await expect(page.getByText('AI相談の開始に失敗しました。')).toBeVisible()
    await expect(page.getByPlaceholder('質問を入力（Ctrl+Enter で送信）')).toBeEnabled()
  })
})
