import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const questions = [
  {
    id: 'question-12',
    number: 12,
    title: '認証の基本',
    tags: ['基礎', '重要'],
    stats: { correct: 2, partial: 1, wrong: 0, weakness: 0.2, last_answered_at: null },
  },
  {
    id: 'question-1000',
    number: 1000,
    title: '設計の考え方',
    tags: ['応用'],
    stats: { correct: 0, partial: 1, wrong: 2, weakness: 0.75, last_answered_at: null },
  },
  {
    id: 'question-25',
    number: 25,
    title: '運用の確認事項',
    tags: ['基礎'],
    stats: { correct: 0, partial: 0, wrong: 0, weakness: null, last_answered_at: null },
  },
]

function json(route, body) {
  return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
}

async function setupQuestionListApi(page, context) {
  const requests = []

  await setupAuthenticatedApi(page, context, async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/drill/tags/') {
      return json(route, [
        { id: 1, name: '基礎', question_count: 2 },
        { id: 2, name: '応用', question_count: 1 },
        { id: 3, name: '重要', question_count: 1 },
      ])
    }

    if (url.pathname === '/api/drill/questions/') {
      requests.push(Object.fromEntries(url.searchParams))
      const tagId = url.searchParams.get('tag_id')
      const query = url.searchParams.get('q')?.toLocaleLowerCase('ja') ?? ''
      const sort = url.searchParams.get('sort') ?? 'number'
      let result = questions.filter((question) => {
        const matchesTag = !tagId || (tagId === '1' ? question.tags.includes('基礎') : question.tags.includes('応用'))
        return matchesTag && question.title.toLocaleLowerCase('ja').includes(query)
      })

      result = [...result].sort((left, right) => {
        if (sort === 'weakness') {
          return (right.stats.weakness ?? -1) - (left.stats.weakness ?? -1)
        }
        return left.number - right.number
      })
      return json(route, result)
    }

    return route.fulfill({ status: 404, contentType: 'application/json', body: '{}' })
  })

  return requests
}

test.describe('Question list', () => {
  test('shows every tag, rating summary, weakness, and question links', async ({ page, context }) => {
    await setupQuestionListApi(page, context)
    await page.goto('/questions')

    await expect(page.getByRole('heading', { name: '問題一覧' })).toBeVisible()
    const firstQuestion = page.getByRole('article', { name: 'Q12 認証の基本' })
    await expect(firstQuestion).toContainText('基礎')
    await expect(firstQuestion).toContainText('重要')
    await expect(firstQuestion).toContainText('○2 △1 ×0')
    await expect(firstQuestion).toContainText('20%')
    await expect(firstQuestion.getByRole('link', { name: '解く' })).toHaveAttribute('href', '/drill/12')
    await expect(firstQuestion.getByRole('link', { name: '解説' })).toHaveAttribute('href', '/questions/12')
    await expect(page.getByText('3 問中 3 問を表示')).toBeVisible()
    await expect(page.getByText('Q1000', { exact: true })).toBeVisible()
    await expect(page.getByRole('article', { name: 'Q25 運用の確認事項' })).toContainText('未回答')
  })

  test('filters immediately by tag and stores the selection in the URL', async ({ page, context }) => {
    const requests = await setupQuestionListApi(page, context)
    await page.goto('/questions')

    await page.getByRole('button', { name: '応用 1問' }).click()
    await expect(page).toHaveURL(/\/questions\?tag=2&sort=number$/)
    await expect(page.getByText('3 問中 1 問を表示')).toBeVisible()
    await expect(page.getByText('設計の考え方')).toBeVisible()
    await expect(page.getByText('認証の基本')).toBeHidden()
    expect(requests.some((params) => params.tag_id === '2')).toBe(true)
  })

  test('debounces title search and keeps it in the URL', async ({ page, context }) => {
    const requests = await setupQuestionListApi(page, context)
    await page.goto('/questions')

    await page.getByRole('searchbox', { name: 'タイトル検索' }).fill('認証')
    await expect(page).toHaveURL(/q=%E8%AA%8D%E8%A8%BC/)
    await expect(page.getByText('3 問中 1 問を表示')).toBeVisible()
    expect(requests.filter((params) => params.q === '認証')).toHaveLength(1)
  })

  test('sorts by weakness and restores all filters from the URL', async ({ page, context }) => {
    const requests = await setupQuestionListApi(page, context)
    await page.goto('/questions?tag=1&q=%E9%81%8B%E7%94%A8&sort=weakness')

    await expect(page.getByRole('button', { name: '基礎 2問' })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByRole('searchbox', { name: 'タイトル検索' })).toHaveValue('運用')
    await expect(page.getByRole('button', { name: '苦手度順' })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByText('運用の確認事項')).toBeVisible()
    expect(requests.some((params) => params.tag_id === '1' && params.q === '運用' && params.sort === 'weakness')).toBe(true)
  })

  test('shows an empty message and never overflows on mobile', async ({ page, context }) => {
    await page.setViewportSize({ width: 375, height: 800 })
    await setupQuestionListApi(page, context)
    await page.goto('/questions?q=%E8%A9%B2%E5%BD%93%E3%81%AA%E3%81%97')

    await expect(page.getByText('条件に一致する問題はありません。')).toBeVisible()
    const dimensions = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }))
    expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.clientWidth)
  })
})
