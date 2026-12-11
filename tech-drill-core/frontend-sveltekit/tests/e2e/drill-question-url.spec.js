import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const sessionId = '11111111-1111-4111-8111-111111111111'
const firstQuestionId = '22222222-2222-4222-8222-222222222222'
const nextQuestionId = '33333333-3333-4333-8333-333333333333'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

test('records the answer in place and moves only with navigation buttons', async ({
  page,
  context,
}) => {
  let nextCallCount = 0
  let seenWasMarked = false

  await setupAuthenticatedApi(page, context, async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname

    if (path === '/api/drill/tags/') return json(route, [])
    if (path === '/api/drill/sessions/' && request.method() === 'POST') {
      return json(route, {
        id: sessionId,
        mode: 'endless',
        tag_id: null,
        tag_name: null,
        weak_only: false,
        set_size: null,
        answered: 0,
        correct: 0,
        partial: 0,
        wrong: 0,
        started_at: '2026-01-01T00:00:00Z',
        completed_at: null,
      })
    }
    if (path === `/api/drill/sessions/${sessionId}/`) {
      return json(route, {
        id: sessionId,
        mode: 'endless',
        tag_id: null,
        tag_name: null,
        weak_only: false,
        set_size: null,
        answered: 0,
        correct: 0,
        partial: 0,
        wrong: 0,
        started_at: '2026-01-01T00:00:00Z',
        completed_at: null,
      })
    }
    if (path === `/api/drill/sessions/${sessionId}/next/`) {
      nextCallCount += 1
      return json(route, {
        question:
          nextCallCount === 1
            ? { id: firstQuestionId, number: 1 }
            : { id: nextQuestionId, number: 2 },
        message: '',
      })
    }
    if (path === `/api/drill/sessions/${sessionId}/adjacent/`) {
      expect(url.searchParams.get('current_number')).toBe('1')
      expect(url.searchParams.get('direction')).toBe('next')
      return json(route, { question: { id: nextQuestionId, number: 2 }, message: '' })
    }
    if (path === '/api/drill/questions/by-number/1/') {
      seenWasMarked = url.searchParams.get('mark_seen') === 'true'
      return json(route, {
        id: firstQuestionId,
        number: 1,
        title: '最初の問題',
        question_text: '最初の問い',
        hint_text: '',
        answer_text: '最初の答え',
        explanation_text: '',
        tags: [],
        links: [],
      })
    }
    if (path === '/api/drill/questions/by-number/2/') {
      return json(route, {
        id: nextQuestionId,
        number: 2,
        title: '次の問題',
        question_text: '次の問い',
        hint_text: '',
        answer_text: '次の答え',
        explanation_text: '',
        tags: [],
        links: [],
      })
    }
    if (path === '/api/drill/answers/' && request.method() === 'POST') {
      expect(request.postDataJSON()).toEqual({
        question_id: firstQuestionId,
        result: 'correct',
        session_id: sessionId,
      })
      return json(route, { id: 1 }, 201)
    }
    return json(route, {}, 404)
  })

  await page.goto('/drill')
  await page.getByRole('button', { name: '出題スタート' }).click()
  await expect(page).toHaveURL(`/drill/1?session=${sessionId}`)
  await expect(page.getByText('最初の問い')).toBeVisible()
  expect(seenWasMarked).toBe(true)

  await page.reload()
  await expect(page.getByText('最初の問い')).toBeVisible()
  await page.getByRole('button', { name: '答えを見る' }).click()
  await page.getByRole('button', { name: '○' }).click()

  await expect(page).toHaveURL(`/drill/1?session=${sessionId}`)
  await expect(page.getByText('最初の問い')).toBeVisible()
  await page.locator('.question-navigation button').last().click()
  await expect(page).toHaveURL(`/drill/2?session=${sessionId}`)
  await expect(page.getByText('次の問い')).toBeVisible()
})

test('shows navigation and moves to the next question without a session', async ({
  page,
  context,
}) => {
  await setupAuthenticatedApi(page, context, async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname

    if (path === '/api/drill/questions/by-number/1/') {
      return json(route, {
        id: firstQuestionId,
        number: 1,
        title: '最初の問題',
        question_text: '最初の問い',
        hint_text: '',
        answer_text: '最初の答え',
        explanation_text: '',
        tags: [],
        links: [],
      })
    }
    if (path === '/api/drill/questions/by-number/2/') {
      return json(route, {
        id: nextQuestionId,
        number: 2,
        title: '次の問題',
        question_text: '次の問い',
        hint_text: '',
        answer_text: '次の答え',
        explanation_text: '',
        tags: [],
        links: [],
      })
    }
    if (path === '/api/drill/questions/adjacent/') {
      expect(url.searchParams.get('current_number')).toBe('1')
      expect(url.searchParams.get('direction')).toBe('next')
      return json(route, { question: { id: nextQuestionId, number: 2 }, message: '' })
    }
    return json(route, {}, 404)
  })

  await page.goto('/drill/1')

  const navigation = page.getByRole('navigation', { name: '問題ナビゲーション' })
  await expect(navigation.getByRole('button', { name: '前へ' })).toBeVisible()
  await expect(navigation.getByRole('button', { name: 'ランダム' })).toBeVisible()
  await navigation.getByRole('button', { name: '次へ' }).click()
  await expect(page).toHaveURL('/drill/2')
  await expect(page.getByText('次の問い')).toBeVisible()
})
