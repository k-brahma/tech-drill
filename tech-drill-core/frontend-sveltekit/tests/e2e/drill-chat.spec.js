import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const sessionId = '11111111-1111-4111-8111-111111111111'
const questionId = '22222222-2222-4222-8222-222222222222'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function openQuestion(page, context, chatBody) {
  await setupAuthenticatedApi(page, context, async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname

    if (path === '/api/drill/tags/') return json(route, [])
    if (path === '/api/drill/sessions/' && request.method() === 'POST') {
      return json(
        route,
        {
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
        },
        201
      )
    }
    if (path === `/api/drill/sessions/${sessionId}/next/`) {
      return json(route, {
        question: { id: questionId, number: 1 },
        message: '',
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
    if (path === '/api/drill/questions/by-number/1/') {
      return json(route, {
        id: questionId,
        number: 1,
        title: '基本問題',
        question_text: '問いの本文',
        hint_text: '',
        answer_text: '答えの本文',
        explanation_text: '',
        tags: [],
        links: [],
      })
    }
    if (path === `/api/drill/questions/${questionId}/thread/`) {
      return json(route, {
        id: '33333333-3333-4333-8333-333333333333',
        question_id: questionId,
        messages: [
          {
            id: 1,
            role: 'assistant',
            content: '以前の回答',
            created_at: '2026-01-01T00:00:00Z',
          },
        ],
      })
    }
    if (path === `/api/drill/questions/${questionId}/chat/`) {
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        headers: { 'Cache-Control': 'no-cache' },
        body: chatBody,
      })
    }

    return json(route, {}, 404)
  })

  await page.goto('/drill')
  await page.getByRole('button', { name: '出題スタート' }).click()
  await page.getByRole('button', { name: 'この問題について AI に相談する' }).click()
  await expect(page.getByText('以前の回答')).toBeVisible()
  await expect(page.getByPlaceholder('質問を入力（Ctrl+Enter で送信）')).toHaveAttribute(
    'rows',
    '10'
  )
}

test('shows the completed streamed reply', async ({ page, context }) => {
  await openQuestion(
    page,
    context,
    'data: {"delta":"前半"}\n\ndata: {"delta":"と後半"}\n\ndata: {"done":true,"message_id":2}\n\n'
  )

  await page.getByPlaceholder('質問を入力（Ctrl+Enter で送信）').fill('詳しく教えて')
  await page.getByRole('button', { name: '送信', exact: true }).click()
  await expect(page.getByText('前半と後半')).toBeVisible()
})

test('shows an error event from the stream', async ({ page, context }) => {
  await openQuestion(page, context, 'data: {"error":"相談機能を利用できません。"}\n\n')

  await page.getByPlaceholder('質問を入力（Ctrl+Enter で送信）').fill('詳しく教えて')
  await page.getByRole('button', { name: '送信', exact: true }).click()
  await expect(page.getByText('相談機能を利用できません。')).toBeVisible()
})

test('creates a draft from an existing conversation with a separate action', async ({
  page,
  context,
}) => {
  await setupAuthenticatedApi(page, context, async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname

    if (path === '/api/drill/questions/by-number/1/') {
      return json(route, {
        id: questionId,
        number: 1,
        title: '基本問題',
        question_text: '問いの本文',
        hint_text: '',
        answer_text: '答えの本文',
        explanation_text: '',
        tags: [],
        links: [],
      })
    }
    if (path === `/api/drill/questions/${questionId}/thread/`) {
      return json(route, {
        id: '33333333-3333-4333-8333-333333333333',
        question_id: questionId,
        messages: [
          { id: 1, role: 'user', content: '別の観点も教えて', created_at: '2026-01-01T00:00:00Z' },
          {
            id: 2,
            role: 'assistant',
            content: '関連する観点です。',
            created_at: '2026-01-01T00:00:01Z',
          },
        ],
      })
    }
    if (
      path === `/api/drill/questions/${questionId}/draft-from-chat/` &&
      request.method() === 'POST'
    ) {
      return json(route, {
        intent: 'generate',
        message: '会話から下書きを作成しました。',
        matches: [],
        drafts: [
          {
            title: '会話で見つけた論点',
            tag_name: '基礎',
            question_text: '別の観点を説明してください。',
            hint_text: '',
            answer_text: '観点を分けて説明します。',
            explanation_text: '',
            links: [],
          },
        ],
      })
    }
    return json(route, {}, 404)
  })

  await page.goto('/drill/1')
  await page.getByRole('button', { name: 'この問題について AI に相談する' }).click()
  const createButton = page.getByRole('button', { name: 'この会話からカードを作る' })
  await expect(createButton).toBeEnabled()
  await createButton.click()

  await expect(page.getByText('会話から下書きを作成しました。')).toBeVisible()
  await expect(page.getByLabel('タイトル')).toHaveValue('会話で見つけた論点')
  await expect(page.getByRole('button', { name: '送信', exact: true })).toBeVisible()
})
