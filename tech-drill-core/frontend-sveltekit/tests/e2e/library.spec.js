import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function openLibrary(page, context, handler) {
  await setupAuthenticatedApi(page, context, handler)
  await page.goto('/library')
  await expect(page.getByRole('heading', { name: '問題ライブラリ' })).toBeVisible({
    timeout: 10000,
  })
}

test.describe('Problem library', () => {
  test('shows matching cards returned by a search request', async ({ page, context }) => {
    await openLibrary(page, context, async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/api/drill/library/ask/' && request.method() === 'POST') {
        return json(route, {
          intent: 'search',
          message: '関連するカードが見つかりました。',
          matches: [
            { number: 12, title: 'アクセス制御の基本', reason: '入力内容に近い論点です。' },
          ],
          drafts: [],
        })
      }
      return json(route, {}, 404)
    })

    await page.getByLabel('ライブラリへの質問').fill('アクセス制御に関する問題はある？')
    await page.getByRole('button', { name: 'AI に聞く' }).click()

    await expect(page.getByText('関連するカードが見つかりました。')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Q12 アクセス制御の基本' })).toBeVisible()
    await expect(page.getByText('入力内容に近い論点です。')).toBeVisible()
    await expect(page.getByRole('link', { name: '解く' })).toHaveAttribute('href', '/drill/12')
    await expect(page.getByRole('link', { name: '解説' })).toHaveAttribute('href', '/questions/12')
  })

  test('shows generated draft cards without saving them', async ({ page, context }) => {
    await openLibrary(page, context, async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/api/drill/library/ask/' && request.method() === 'POST') {
        return json(route, {
          intent: 'generate',
          message: '下書きを1件作成しました。',
          matches: [],
          drafts: [
            {
              title: '境界条件を考える',
              tag_name: '設計',
              question_text: '境界条件を確認する目的は何ですか。',
              hint_text: '入力の端に注目します。',
              answer_text: '想定外の振る舞いを早く見つけるためです。',
              explanation_text: '代表値だけでなく端の値も確認します。',
              links: [],
            },
          ],
        })
      }
      return json(route, {}, 404)
    })

    await page.getByLabel('ライブラリへの質問').fill('境界条件の問題を1問追加して')
    await page.getByRole('button', { name: 'AI に聞く' }).click()

    await expect(page.getByText('下書きを1件作成しました。')).toBeVisible()
    await expect(page.getByLabel('タイトル')).toHaveValue('境界条件を考える')
    await expect(page.getByRole('button', { name: '採用して登録' })).toBeVisible()
    await expect(page.getByRole('button', { name: '破棄' })).toBeVisible()
  })

  test('excludes an unreachable link when adopting a draft', async ({ page, context }) => {
    let savedPayload = null
    await openLibrary(page, context, async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/api/drill/library/ask/' && request.method() === 'POST') {
        return json(route, {
          intent: 'generate',
          message: '下書きを作成しました。',
          matches: [],
          drafts: [
            {
              title: '検証可能な説明',
              tag_name: '基礎',
              question_text: '説明を検証可能にするには何が必要ですか。',
              hint_text: '',
              answer_text: '根拠と確認手順を示します。',
              explanation_text: '',
              links: [
                { url: 'https://docs.example.test/verified', reachable: true },
                { url: 'https://docs.example.test/unverified', reachable: false },
              ],
            },
          ],
        })
      }
      if (path === '/api/drill/questions/' && request.method() === 'POST') {
        savedPayload = request.postDataJSON()
        return json(
          route,
          {
            id: '44444444-4444-4444-8444-444444444444',
            number: 1001,
            title: savedPayload.title,
            question_text: savedPayload.question_text,
            hint_text: savedPayload.hint_text,
            answer_text: savedPayload.answer_text,
            explanation_text: savedPayload.explanation_text,
            tags: [savedPayload.tag_name],
            links: savedPayload.links,
          },
          201
        )
      }
      return json(route, {}, 404)
    })

    await page.getByLabel('ライブラリへの質問').fill('確認方法の問題を追加して')
    await page.getByRole('button', { name: 'AI に聞く' }).click()

    const warning = page.getByText('到達確認できませんでした')
    await expect(warning).toBeVisible()
    const uncheckedLink = page.getByLabel('https://docs.example.test/unverified を保存する')
    await expect(uncheckedLink).not.toBeChecked()
    await page.getByRole('button', { name: '採用して登録' }).click()

    await expect(page.getByText('Q1001 として登録しました')).toBeVisible()
    expect(savedPayload.links).toEqual([
      { url: 'https://docs.example.test/verified', label: '', note: '' },
    ])
  })
})
