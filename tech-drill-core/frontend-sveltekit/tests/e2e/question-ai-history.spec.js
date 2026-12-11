import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const questionId = '22222222-2222-4222-8222-222222222222'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

test('shows AI grading and consultation history on the question page', async ({
  page,
  context,
}) => {
  await setupAuthenticatedApi(page, context, async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/api/drill/questions/by-number/42/') {
      return json(route, {
        id: questionId,
        number: 42,
        title: '確認問題',
        question_text: '問いの本文',
        hint_text: '',
        answer_text: '答えの本文',
        explanation_text: '',
        tags: [],
        links: [],
        locally_edited_at: null,
      })
    }
    if (path === `/api/drill/questions/${questionId}/reviews/`) {
      return json(route, [
        {
          id: 10,
          answer_text: '自分の回答文',
          verdict: 'partial',
          score: 70,
          feedback: 'もう一段整理できます。',
          created_at: '2026-01-01T00:00:00Z',
        },
      ])
    }
    if (path === `/api/drill/questions/${questionId}/thread/`) {
      return json(route, {
        id: '33333333-3333-4333-8333-333333333333',
        question_id: questionId,
        messages: [
          { id: 1, role: 'user', content: '補足を教えて', created_at: '2026-01-01T00:01:00Z' },
          {
            id: 2,
            role: 'assistant',
            content: '補足の回答です。',
            created_at: '2026-01-01T00:02:00Z',
          },
        ],
      })
    }
    return json(route, {}, 404)
  })

  await page.goto('/questions/42')
  await page.waitForLoadState('networkidle')

  await expect(page.getByRole('link', { name: 'この問題を解く' })).toHaveAttribute(
    'href',
    '/drill/42'
  )
  await expect(page.getByRole('heading', { name: 'AI 採点の履歴' })).toBeVisible()
  await expect(page.getByText('自分の回答文')).toBeVisible()
  await expect(page.getByText('70点')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'AI との相談' })).toBeVisible()
  await expect(page.getByText('補足を教えて')).toBeVisible()
  await expect(page.getByText('補足の回答です。')).toBeVisible()
})
