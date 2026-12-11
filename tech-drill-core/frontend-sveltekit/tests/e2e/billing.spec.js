import { expect, test } from '@playwright/test'
import { setupAuthenticatedApi } from './helpers/auth.js'

const CHECKOUT_URL = 'https://checkout.stripe.test/c/pay/cs_test_1'
const PORTAL_URL = 'https://billing.stripe.test/p/session/test_1'
const questionId = '22222222-2222-4222-8222-222222222222'

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

function billingStatus(overrides = {}) {
  return {
    stripe_enabled: true,
    has_billing_account: false,
    subscription: null,
    balance: {
      monthly: 0,
      purchased: 40,
      total: 40,
      spendable: 40,
      monthly_active: false,
      monthly_period_end: null,
    },
    plans: [
      {
        code: 'standard',
        name: 'Standard',
        currency: 'jpy',
        amount_minor: 1200,
        monthly_credits: 3000,
      },
    ],
    credit_packs: [
      { code: 'small', name: 'Small', currency: 'jpy', amount_minor: 500, credits: 800 },
    ],
    policy: {
      monthly_rollover: false,
      past_due_grace_days: 7,
      input_credits_per_1k: 1,
      output_credits_per_1k: 5,
      initial_credits: 100,
    },
    usage_summary: {
      days: 30,
      total_credits: 60,
      total_calls: 3,
      avg_credits_per_call: 20,
      daily: [],
      by_feature: [
        { key: 'chat', credits: 45, calls: 2, input_tokens: 9000, output_tokens: 3000 },
        { key: 'grade', credits: 15, calls: 1, input_tokens: 3000, output_tokens: 1000 },
      ],
    },
    ledger_entries: [
      {
        id: 2,
        kind: 'consumption',
        amount: -15,
        monthly_delta: 0,
        purchased_delta: -15,
        balance_after: 40,
        feature: 'grade',
        created_at: '2026-09-18T10:00:00Z',
      },
      {
        id: 1,
        kind: 'initial_grant',
        amount: 100,
        monthly_delta: 0,
        purchased_delta: 100,
        balance_after: 100,
        feature: '',
        created_at: '2026-09-01T10:00:00Z',
      },
    ],
    purchase_history: [],
    ...overrides,
  }
}

const activeSubscription = {
  plan_code: 'standard',
  plan_name: 'Standard',
  status: 'active',
  is_active: true,
  current_period_end: '2026-10-19T00:00:00Z',
  cancel_at_period_end: false,
  past_due_since: null,
  grace_until: null,
}

const insufficientCredits = {
  code: 'insufficient_credits',
  detail: 'AIクレジットが不足しています',
  reason: 'library_ask',
  required_credits: 1,
  balance: 0,
  monthly_balance: 0,
  purchased_balance: 0,
  subscription_status: '',
  has_subscription: false,
}

/** Stripe のページ遷移を横取りして、外部へ出ずに到達 URL だけ確認できるようにする。 */
async function stubStripePages(page) {
  await page.route(/https:\/\/(checkout|billing)\.stripe\.test\/.*/, (route) =>
    route.fulfill({ status: 200, contentType: 'text/html', body: '<h1>Stripe stub</h1>' })
  )
}

async function openBilling(page, context, handler) {
  await stubStripePages(page)
  await setupAuthenticatedApi(page, context, handler)
  await page.goto('/billing')
  await expect(page.getByRole('heading', { name: 'プラン・クレジット', level: 1 })).toBeVisible({
    timeout: 10000,
  })
}

test.describe('Billing page', () => {
  test('shows the current plan, renewal date, balance by bucket and usage', async ({
    page,
    context,
  }) => {
    await openBilling(page, context, async (route) => {
      const path = new URL(route.request().url()).pathname
      if (path === '/api/billing/status/') {
        return json(
          route,
          billingStatus({
            subscription: activeSubscription,
            has_billing_account: true,
            balance: {
              monthly: 2500,
              purchased: 40,
              total: 2540,
              spendable: 2540,
              monthly_active: true,
              monthly_period_end: '2026-10-19T00:00:00Z',
            },
          })
        )
      }
      return json(route, {}, 404)
    })

    await expect(page.getByText('Standard', { exact: true })).toBeVisible()
    await expect(page.getByTestId('subscription-status')).toHaveText('有効')
    await expect(page.getByText(/次回更新日: 2026年10月19日/)).toBeVisible()
    await expect(page.getByTestId('balance-spendable')).toHaveText('2,540')
    await expect(page.getByTestId('balance-monthly')).toHaveText('2,500')
    await expect(page.getByTestId('balance-purchased')).toHaveText('40')
    await expect(page.getByText('購入分に有効期限はありません。')).toBeVisible()
    await expect(page.getByRole('button', { name: 'プランに加入する' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'サブスクリプションの管理' })).toBeVisible()
    const usage = page.locator('section', { has: page.getByRole('heading', { name: /AI 利用/ }) })
    await expect(usage.getByText('AI 相談')).toBeVisible()
    await expect(usage.getByText('45 クレジット / 2 回')).toBeVisible()
    const ledger = page.getByRole('table').first()
    await expect(ledger.getByText('AI 利用')).toBeVisible()
    await expect(ledger.getByText('-15')).toBeVisible()
    await expect(page.getByRole('link', { name: '特定商取引法に基づく表示' })).toHaveAttribute(
      'href',
      '/tokutei'
    )
  })

  test('subscribe button redirects to the Stripe Checkout URL', async ({ page, context }) => {
    let requestedPlan = null
    await openBilling(page, context, async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/api/billing/status/') return json(route, billingStatus())
      if (path === '/api/billing/checkout/subscription/' && request.method() === 'POST') {
        requestedPlan = request.postDataJSON().plan_code
        return json(route, { url: CHECKOUT_URL })
      }
      return json(route, {}, 404)
    })

    // ja-JP の通貨記号は全角（￥）で表示される
    await expect(page.getByText('￥1,200 / 月（税込）・毎月 3,000 クレジット')).toBeVisible()
    await page.getByRole('button', { name: 'プランに加入する' }).click()

    await expect(page).toHaveURL(CHECKOUT_URL)
    expect(requestedPlan).toBe('standard')
  })

  test('manage subscription redirects to the Stripe Customer Portal', async ({ page, context }) => {
    await openBilling(page, context, async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/api/billing/status/') {
        return json(
          route,
          billingStatus({ subscription: activeSubscription, has_billing_account: true })
        )
      }
      if (path === '/api/billing/portal/' && request.method() === 'POST') {
        return json(route, { url: PORTAL_URL })
      }
      return json(route, {}, 404)
    })

    await page.getByRole('button', { name: 'サブスクリプションの管理' }).click()

    await expect(page).toHaveURL(PORTAL_URL)
  })

  test('pack purchase redirects to Checkout even without a subscription', async ({
    page,
    context,
  }) => {
    let requestedPack = null
    await openBilling(page, context, async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/api/billing/status/') return json(route, billingStatus())
      if (path === '/api/billing/checkout/pack/' && request.method() === 'POST') {
        requestedPack = request.postDataJSON().pack_code
        return json(route, { url: CHECKOUT_URL })
      }
      return json(route, {}, 404)
    })

    await page.getByRole('button', { name: '購入: Small' }).click()

    await expect(page).toHaveURL(CHECKOUT_URL)
    expect(requestedPack).toBe('small')
  })

  test('shows a clear message when checkout is rejected', async ({ page, context }) => {
    await openBilling(page, context, async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/api/billing/status/') return json(route, billingStatus())
      if (path === '/api/billing/checkout/subscription/') {
        return json(route, { detail: 'Email verification is required before purchase' }, 400)
      }
      return json(route, {}, 404)
    })

    await page.getByRole('button', { name: 'プランに加入する' }).click()

    await expect(page.getByRole('alert')).toHaveText('メール認証が完了するまで購入できません。')
    await expect(page).toHaveURL(/\/billing$/)
  })
})

test.describe('Insufficient credits dialog', () => {
  test('a 402 from an AI request opens the purchase dialog', async ({ page, context }) => {
    await stubStripePages(page)
    await setupAuthenticatedApi(page, context, async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/api/drill/library/ask/') return json(route, insufficientCredits, 402)
      if (path === '/api/billing/status/') {
        return json(
          route,
          billingStatus({ balance: { ...billingStatus().balance, purchased: 0, spendable: 0 } })
        )
      }
      if (path === '/api/billing/checkout/pack/' && request.method() === 'POST') {
        return json(route, { url: CHECKOUT_URL })
      }
      return json(route, {}, 404)
    })
    await page.goto('/library')
    await expect(page.getByRole('heading', { name: '問題ライブラリ' })).toBeVisible({
      timeout: 10000,
    })

    await page.getByLabel('ライブラリへの質問').fill('探して')
    await page.getByRole('button', { name: 'AI に聞く' }).click()

    const dialog = page.getByRole('dialog', { name: 'AI クレジットが不足しています' })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByTestId('dialog-balance')).toHaveText('0')
    await expect(dialog.getByRole('button', { name: 'プランに加入する' })).toBeVisible()

    await dialog.getByRole('button', { name: '購入: Small' }).click()
    await expect(page).toHaveURL(CHECKOUT_URL)
  })

  test('a 402 from the streaming chat also opens the dialog', async ({ page, context }) => {
    await setupAuthenticatedApi(page, context, async (route) => {
      const path = new URL(route.request().url()).pathname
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
        return json(route, { id: 'thread-1', question_id: questionId, messages: [] })
      }
      if (path === `/api/drill/questions/${questionId}/chat/`) {
        return json(route, { ...insufficientCredits, reason: 'chat' }, 402)
      }
      if (path === '/api/billing/status/') {
        return json(route, billingStatus({ subscription: activeSubscription }))
      }
      return json(route, {}, 404)
    })
    await page.goto('/drill/1')
    await page.getByRole('button', { name: 'この問題について AI に相談する' }).click()

    await page.getByPlaceholder('質問を入力（Ctrl+Enter で送信）').fill('教えて')
    await page.getByRole('button', { name: '送信', exact: true }).click()

    const dialog = page.getByRole('dialog', { name: 'AI クレジットが不足しています' })
    await expect(dialog).toBeVisible()
    await expect(page.getByText('AIクレジットが不足しています。')).toBeVisible()
    // 加入済みなら加入ボタンは出さず、パック購入だけを勧める
    await expect(dialog.getByRole('button', { name: 'プランに加入する' })).toHaveCount(0)
    await expect(dialog.getByRole('button', { name: '購入: Small' })).toBeVisible()
  })
})

test.describe('Checkout result pages', () => {
  test('success page refreshes the status after the webhook lands', async ({ page, context }) => {
    let calls = 0
    await setupAuthenticatedApi(page, context, async (route) => {
      const path = new URL(route.request().url()).pathname
      if (path === '/api/billing/status/') {
        calls += 1
        // 1 回目は webhook 反映前、2 回目は反映後
        return json(
          route,
          calls === 1
            ? billingStatus()
            : billingStatus({
                subscription: activeSubscription,
                balance: {
                  monthly: 3000,
                  purchased: 40,
                  total: 3040,
                  spendable: 3040,
                  monthly_active: true,
                  monthly_period_end: '2026-10-19T00:00:00Z',
                },
              })
        )
      }
      return json(route, {}, 404)
    })

    await page.goto('/billing/success?session_id=cs_test_1')
    await expect(page.getByTestId('success-plan-status')).toHaveText('プランに加入していません')
    await expect(page.getByTestId('success-balance')).toHaveText('40')

    await page.getByRole('button', { name: '最新の状態に更新' }).click()

    await expect(page.getByTestId('success-plan-status')).toHaveText('Standard（有効）')
    await expect(page.getByTestId('success-balance')).toHaveText('3,040')
  })

  test('cancel page links back to the billing page', async ({ page, context }) => {
    await setupAuthenticatedApi(page, context, async (route) => json(route, {}, 404))

    await page.goto('/billing/cancel')

    await expect(page.getByRole('heading', { name: '手続きは完了していません' })).toBeVisible()
    await expect(page.getByRole('link', { name: 'プラン・クレジットへ' })).toHaveAttribute(
      'href',
      '/billing'
    )
  })
})

test.describe('Legal pages', () => {
  test('tokutei page is public and shows the seller and prices', async ({ page }) => {
    await page.route('**/api/**', (route) => json(route, { detail: 'Not authenticated' }, 401))

    await page.goto('/tokutei')

    await expect(
      page.getByRole('heading', { name: '特定商取引法に基づく表示', level: 1 })
    ).toBeVisible()
    await expect(page.getByText('ガラパゴスタディー有限会社', { exact: true })).toBeVisible()
    await expect(page.getByText(/月額 980円（税込）/)).toBeVisible()
    await expect(page).toHaveURL(/\/tokutei$/)
  })

  for (const [path, heading] of [
    ['/tokutei', '特定商取引法に基づく表示'],
    ['/terms', '利用規約'],
    ['/privacy', 'プライバシーポリシー'],
  ]) {
    test(`${path} has no placeholders left to fill in`, async ({ page }) => {
      await page.route('**/api/**', (route) => json(route, { detail: 'Not authenticated' }, 401))

      await page.goto(path)

      await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
      await expect(page.getByText('最終更新日: 2026年9月19日')).toBeVisible()
      await expect(page.getByText(/要記入/)).toHaveCount(0)
    })
  }
})
