import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const sessionId = '11111111-1111-4111-8111-111111111111'
const questionId = '22222222-2222-4222-8222-222222222222'

const question = {
  id: questionId,
  number: 42,
  title: '確認問題',
  question_text: '問いの本文',
  hint_text: '考えるためのヒント',
  answer_text: '答えの本文',
  explanation_text: '答えの解説',
  tags: ['基礎'],
  links: [{ url: 'https://example.com/reference', label: '', note: '参考資料' }],
  locally_edited_at: '2026-01-01T00:00:00Z',
}

function json(route, body, status = 200) {
  return route.fulfill({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
}

async function mockDrillQuestion(page, context) {
  await setupAuthenticatedApi(page, context, async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname

    if (path === '/api/drill/tags/') {
      await json(route, [{ id: 7, name: '基礎', question_count: 1 }])
      return
    }
    if (path === '/api/drill/sessions/' && request.method() === 'POST') {
      await json(route, { id: sessionId, mode: 'endless', set_size: null }, 201)
      return
    }
    if (path === `/api/drill/sessions/${sessionId}/next/`) {
      await json(route, { question: { id: questionId, number: 42 }, message: '' })
      return
    }
    if (path === `/api/drill/sessions/${sessionId}/`) {
      await json(route, { id: sessionId, mode: 'endless', set_size: null, answered: 0 })
      return
    }
    if (path === '/api/drill/questions/by-number/42/') {
      await json(route, question)
      return
    }
    if (path === `/api/drill/questions/${questionId}/grade/` && request.method() === 'POST') {
      expect(request.postDataJSON()).toEqual({ answer_text: '自分で考えた回答' })
      await json(route, {
        review_id: 10,
        verdict: 'partial',
        score: 70,
        feedback: '**要点**をもう一度整理すると、さらに良くなります。',
      })
      return
    }

    await json(route, {}, 404)
  })
}

test('grades a written answer and presents the recommendation without recording it', async ({
  page,
  context,
}) => {
  await mockDrillQuestion(page, context)

  await page.goto('/drill')
  await page.getByRole('button', { name: '基礎（1）' }).click()
  await page.getByRole('button', { name: '出題スタート' }).click()

  const answerInput = page.getByLabel('自分の回答')
  await expect(answerInput).toBeVisible()
  await answerInput.fill('自分で考えた回答')
  await page.getByRole('button', { name: 'AI に採点してもらう' }).click()

  await expect(page.getByText('70点')).toBeVisible()
  await expect(page.getByText('要点')).toBeVisible()
  await page.getByRole('button', { name: '答えを見る' }).click()
  await expect(page.getByRole('button', { name: '△（AI の推奨）' })).toBeVisible()
  await expect(answerInput).toHaveValue('自分で考えた回答')
})

test('shows the complete question at its number-based permalink', async ({ page, context }) => {
  await setupAuthenticatedApi(page, context, async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/api/drill/questions/by-number/42/') {
      await json(route, question)
      return
    }
    await json(route, {}, 404)
  })

  await page.goto('/questions/42')
  await page.waitForLoadState('networkidle')

  await expect(page.getByRole('heading', { name: '確認問題' })).toBeVisible()
  await expect(page.getByText('問いの本文')).toBeVisible()
  await page.getByText('ヒント', { exact: true }).click()
  await expect(page.getByText('考えるためのヒント')).toBeVisible()
  await expect(page.getByText('答えの本文')).toBeVisible()
  await expect(page.getByText('答えの解説')).toBeVisible()
  await expect(page.getByRole('link', { name: '参考資料' })).toHaveAttribute(
    'href',
    'https://example.com/reference'
  )
  await expect(page.getByText('アプリ内で編集済み')).toBeVisible()
  await expect(page.getByRole('link', { name: '編集' })).toHaveAttribute(
    'href',
    '/questions/42/edit'
  )
})

test('edits a question and returns to its permalink', async ({ page, context }) => {
  let savedPayload

  await setupAuthenticatedApi(page, context, async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname

    if (path === '/api/drill/questions/by-number/42/') {
      await json(route, question)
      return
    }
    if (path === `/api/drill/questions/${questionId}/` && request.method() === 'PUT') {
      savedPayload = request.postDataJSON()
      await json(route, { ...question, ...savedPayload })
      return
    }
    await json(route, {}, 404)
  })

  await page.goto('/questions/42/edit')
  await expect(page.getByText('保存すると、以後の再取り込みでは上書きされません。')).toBeVisible()
  await page.getByLabel('タイトル').fill('更新した確認問題')
  await page.getByLabel('問題文').fill('更新した問い')
  await page.getByLabel('ヒント').fill('更新したヒント')
  await page.getByLabel('答え').fill('更新した答え')
  await page.getByLabel('解説').fill('更新した解説')
  await page.getByLabel('参照 URL 1').fill('https://example.com/updated')
  await page.getByLabel('参照メモ 1').fill('更新資料')
  await page.getByRole('button', { name: '保存' }).click()

  await expect(page).toHaveURL(/\/questions\/42$/)
  expect(savedPayload).toEqual({
    title: '更新した確認問題',
    question_text: '更新した問い',
    hint_text: '更新したヒント',
    answer_text: '更新した答え',
    explanation_text: '更新した解説',
    links: [
      {
        url: 'https://example.com/updated',
        label: '',
        note: '更新資料',
      },
    ],
  })
})

test('links each history row to the number-based permalink', async ({ page, context }) => {
  await setupAuthenticatedApi(page, context, async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/api/drill/summary/') {
      await json(route, {
        total_questions: 1,
        answered_questions: 1,
        total_answers: 1,
        weak_questions: 0,
        tags: [],
      })
      return
    }
    if (path === '/api/drill/answers/') {
      await json(route, [
        {
          id: 1,
          question_id: questionId,
          question_number: 42,
          question_title: '確認問題',
          result: 'correct',
          answered_at: '2026-01-01T00:01:00Z',
        },
      ])
      return
    }
    if (path === '/api/drill/encounters/') {
      await json(route, [
        {
          question_id: questionId,
          question_number: 42,
          question_title: '確認問題',
          seen_at: '2026-01-01T00:00:30Z',
          last_result: 'correct',
        },
      ])
      return
    }
    await json(route, {}, 404)
  })

  await page.goto('/history')

  await expect(page.getByText('Q42 確認問題').first()).toBeVisible()
  await expect(page.getByRole('link', { name: '解く' }).first()).toHaveAttribute(
    'href',
    '/drill/42'
  )
  await expect(page.getByRole('link', { name: '解説' }).first()).toHaveAttribute(
    'href',
    '/questions/42'
  )
})
