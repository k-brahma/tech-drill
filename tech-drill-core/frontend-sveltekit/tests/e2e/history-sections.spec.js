import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

test('shows encounters and self-ratings with solve and explanation links', async ({
  page,
  context,
}) => {
  await setupAuthenticatedApi(page, context, async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/api/drill/summary/') {
      return json(route, {
        total_questions: 1,
        answered_questions: 1,
        total_answers: 1,
        weak_questions: 0,
        tags: [],
      })
    }
    if (path === '/api/drill/encounters/') {
      return json(route, [
        {
          question_id: '22222222-2222-4222-8222-222222222222',
          question_number: 42,
          question_title: '確認問題',
          seen_at: '2026-01-02T00:00:00Z',
          last_result: null,
        },
      ])
    }
    if (path === '/api/drill/answers/') {
      return json(route, [
        {
          id: 1,
          question_id: '22222222-2222-4222-8222-222222222222',
          question_number: 42,
          question_title: '確認問題',
          result: 'partial',
          answered_at: '2026-01-01T00:00:00Z',
        },
      ])
    }
    return json(route, {}, 404)
  })

  await page.goto('/history')
  await page.waitForLoadState('networkidle')

  await expect(page.getByRole('heading', { name: '最近の出題' })).toBeVisible()
  await expect(page.getByText('未評価')).toBeVisible()
  await expect(page.getByRole('heading', { name: '最近の自己評価' })).toBeVisible()
  await expect(page.getByText('○△× を押したときだけ記録されます')).toBeVisible()
  await expect(page.getByRole('link', { name: '解く' }).first()).toHaveAttribute(
    'href',
    '/drill/42'
  )
  await expect(page.getByRole('link', { name: '解説' }).first()).toHaveAttribute(
    'href',
    '/questions/42'
  )
})
