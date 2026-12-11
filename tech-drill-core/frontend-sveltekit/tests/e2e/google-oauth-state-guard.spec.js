import { test, expect } from '@playwright/test'

// The backend binds the OAuth state to the browser that started the flow (see
// docs/OAUTH_STATE_BINDING.md in langtrail, ported here): /api/auth/google/login sets an
// httpOnly cookie holding the state, and /api/auth/google/callback only accepts a state that
// matches that cookie. The Google login button is currently not exposed on /login (see
// auth.spec.js "should not expose Google OAuth button"), but the /auth/google/callback page
// itself is still reachable directly, so these mocks reproduce the cookie contract against
// that page without going through a popup.
const STATE_COOKIE = 'google_oauth_state'
const STATE_COOKIE_PATH = '/api/auth/google/callback'
const ISSUED_STATE = 'state-issued-to-this-browser'

function mockJwt() {
  const now = Math.floor(Date.now() / 1000)
  const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
  const payload = btoa(JSON.stringify({ exp: now + 3600, iat: now, user_id: 1 }))
  return `${header}.${payload}.mock_signature`
}

const user = {
  id: '1',
  email: 'google-user@example.com',
  full_name: 'Google User',
  email_verified: true,
  date_joined: new Date().toISOString(),
}

function readCookie(cookieHeader, name) {
  const pair = (cookieHeader || '')
    .split(';')
    .map((part) => part.trim())
    .find((part) => part.startsWith(`${name}=`))
  return pair ? pair.slice(name.length + 1) : null
}

async function mockBackend(page) {
  const callbacks = []
  let signedIn = false

  await page.route('**/api/**', async (route) => {
    const request = route.request()
    const url = request.url()

    if (url.includes('/api/auth/google/callback')) {
      const { state } = request.postDataJSON()
      const boundState = readCookie(await request.headerValue('cookie'), STATE_COOKIE)
      callbacks.push({ state, boundState })
      if (!boundState || boundState !== state) {
        return route.fulfill({
          status: 400,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'Invalid or expired OAuth state' }),
        })
      }
      signedIn = true
      return route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({ access: mockJwt(), refresh: 'google-refresh', user }),
      })
    }

    if (url.includes('/api/auth/me')) {
      return signedIn
        ? route.fulfill({ contentType: 'application/json', body: JSON.stringify(user) })
        : route.fulfill({
            status: 401,
            contentType: 'application/json',
            body: JSON.stringify({ detail: 'Not authenticated' }),
          })
    }

    if (url.includes('/api/auth/refresh')) {
      return route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Refresh token is invalid' }),
      })
    }

    return route.fulfill({ status: 404, contentType: 'application/json', body: '{}' })
  })

  return callbacks
}

test.describe('Google OAuth state binding', () => {
  test('completes sign-in when the callback URL is opened with the state cookie bound to it', async ({
    page,
    context,
    baseURL,
  }) => {
    const callbacks = await mockBackend(page)
    await context.addCookies([
      {
        name: STATE_COOKIE,
        value: ISSUED_STATE,
        domain: new URL(baseURL).hostname,
        path: STATE_COOKIE_PATH,
        httpOnly: true,
        sameSite: 'Lax',
      },
    ])

    await page.goto(`/auth/google/callback?code=google-code&state=${ISSUED_STATE}`)

    await expect(page).toHaveURL(/\/drill$/, { timeout: 15000 })
    expect(callbacks).toEqual([{ state: ISSUED_STATE, boundState: ISSUED_STATE }])
  })

  test('shows an error instead of signing in when the callback URL is opened without the state cookie', async ({
    page,
  }) => {
    const callbacks = await mockBackend(page)

    await page.goto(`/auth/google/callback?code=google-code&state=${ISSUED_STATE}`)

    await expect(page.getByRole('heading', { name: 'Google ログインに失敗しました' })).toBeVisible({
      timeout: 15000,
    })
    await expect(page.locator('.error-message')).toHaveText(
      'Google ログインを完了できませんでした。もう一度お試しください。'
    )
    expect(callbacks).toEqual([{ state: ISSUED_STATE, boundState: null }])
    await expect(page).toHaveURL(/\/auth\/google\/callback\?/)
  })
})
