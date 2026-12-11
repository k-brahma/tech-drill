import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const sessionId = '11111111-1111-4111-8111-111111111111'
const questionId = '22222222-2222-4222-8222-222222222222'

function json(route, body, status = 200) {
  return route.fulfill({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
}

test('completes a set and shows the recorded answer in history', async ({ page, context }) => {
  let answered = false

  await setupAuthenticatedApi(page, context, async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname

    if (path === '/api/drill/tags/') {
      await json(route, [{ id: 7, name: '基礎', question_count: 1 }])
      return
    }
    if (path === '/api/drill/sessions/' && request.method() === 'POST') {
      const payload = request.postDataJSON()
      expect(payload).toEqual({
        mode: 'set',
        tag_id: 7,
        weak_only: true,
        set_size: 5,
      })
      await json(
        route,
        {
          id: sessionId,
          mode: 'set',
          tag_id: 7,
          tag_name: '基礎',
          weak_only: true,
          set_size: 5,
          answered: 0,
          correct: 0,
          partial: 0,
          wrong: 0,
          started_at: '2026-01-01T00:00:00Z',
          completed_at: null,
        },
        201
      )
      return
    }
    if (path === `/api/drill/sessions/${sessionId}/next/`) {
      await json(
        route,
        answered
          ? { question: null, message: 'セットの全問に回答しました。' }
          : {
              question: { id: questionId, number: 1 },
              message: '',
            }
      )
      return
    }
    if (path === '/api/drill/questions/by-number/1/') {
      await json(route, {
        id: questionId,
        number: 1,
        title: '基本問題',
        question_text: '問いの本文',
        hint_text: '考えるためのヒント',
        answer_text: '答えの本文',
        explanation_text: '答えの解説',
        tags: ['基礎'],
        links: [],
      })
      return
    }
    if (path === `/api/drill/sessions/${sessionId}/`) {
      await json(route, {
        id: sessionId,
        mode: 'set',
        set_size: 5,
        answered: answered ? 1 : 0,
        correct: answered ? 1 : 0,
        partial: 0,
        wrong: 0,
      })
      return
    }
    if (path === `/api/drill/sessions/${sessionId}/adjacent/`) {
      await json(route, { question: null, message: 'セットの全問に回答しました。' })
      return
    }
    if (path === '/api/drill/answers/' && request.method() === 'POST') {
      expect(request.postDataJSON()).toEqual({
        question_id: questionId,
        result: 'correct',
        session_id: sessionId,
      })
      answered = true
      await json(
        route,
        {
          id: 1,
          question_id: questionId,
          result: 'correct',
          answered_at: '2026-01-01T00:01:00Z',
        },
        201
      )
      return
    }
    if (path === `/api/drill/sessions/${sessionId}/complete/`) {
      await json(route, {
        id: sessionId,
        mode: 'set',
        tag_id: 7,
        tag_name: '基礎',
        weak_only: true,
        set_size: 5,
        answered: 1,
        correct: 1,
        partial: 0,
        wrong: 0,
        started_at: '2026-01-01T00:00:00Z',
        completed_at: '2026-01-01T00:02:00Z',
      })
      return
    }
    if (path === '/api/drill/summary/') {
      await json(route, {
        total_questions: 1,
        answered_questions: 1,
        total_answers: 1,
        weak_questions: 0,
        tags: [{ id: 7, name: '基礎', question_count: 1 }],
      })
      return
    }
    if (path === '/api/drill/answers/' && request.method() === 'GET') {
      await json(route, [
        {
          id: 1,
          question_number: 1,
          question_title: '基本問題',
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
          question_number: 1,
          question_title: '基本問題',
          seen_at: '2026-01-01T00:00:30Z',
          last_result: 'correct',
        },
      ])
      return
    }

    await json(route, {}, 404)
  })

  await page.goto('/drill')
  await page.waitForLoadState('networkidle')
  await expect(page.getByRole('heading', { name: 'ドリルをはじめる' })).toBeVisible()
  await page.getByRole('button', { name: '基礎（1）' }).click()
  await page.getByRole('button', { name: 'セット', exact: true }).click()
  await page.locator('select.set-size').selectOption('5')
  await page.getByLabel('苦手な問題だけ出題する').check()
  await page.getByRole('button', { name: '出題スタート' }).click()

  await expect(page.getByText('問いの本文')).toBeVisible()
  await page.getByRole('button', { name: 'ヒントを見る' }).click()
  await expect(page.getByText('考えるためのヒント')).toBeVisible()
  await page.getByRole('button', { name: '答えを見る' }).click()
  await expect(page.getByText('答えの本文')).toBeVisible()
  await page.getByRole('button', { name: '○' }).click()

  await expect(page.getByText('問いの本文')).toBeVisible()
  await page.locator('.question-navigation button').last().click()
  await expect(page.getByRole('heading', { name: 'おつかれさまでした' })).toBeVisible()
  await expect(page.getByText('セットの全問に回答しました。')).toBeVisible()
  await page.getByRole('link', { name: '履歴を見る' }).click()

  await expect(page).toHaveURL(/\/history$/)
  await expect(page.getByRole('heading', { name: '学習履歴' })).toBeVisible()
  await expect(page.getByText('Q01 基本問題').first()).toBeVisible()
})
