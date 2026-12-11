const ACCESS_TOKEN_KEY = 'tech-drill.auth.access-token'
const REFRESH_TOKEN_KEY = 'tech-drill.auth.refresh-token'
const E2E_AUTH_CLEARED_KEY = 'tech-drill.e2e.auth-cleared'

export function createMockJwt(payload = {}) {
  const now = Math.floor(Date.now() / 1000)
  const defaultPayload = {
    exp: now + 3600,
    iat: now,
    user_id: 1,
    email: 'test@example.com',
  }
  const header = Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url')
  const body = Buffer.from(JSON.stringify({ ...defaultPayload, ...payload })).toString('base64url')
  return `${header}.${body}.mock_signature`
}

export async function setAuthTokens(page, options = {}) {
  const accessToken = options.accessToken || createMockJwt(options.payload)
  const refreshToken = options.refreshToken || 'mock-refresh-token'

  await page.context().addCookies([
    {
      name: 'access_token',
      value: accessToken,
      url: 'http://localhost:5173',
    },
    {
      name: 'refresh_token',
      value: refreshToken,
      url: 'http://localhost:5173',
    },
  ])

  await page.addInitScript(
    ({ access, clearedKey }) => {
      if (window.sessionStorage.getItem(clearedKey) === '1') return
      window.__TECH_DRILL_E2E_ACCESS_TOKEN__ = access
    },
    {
      access: accessToken,
      clearedKey: E2E_AUTH_CLEARED_KEY,
    }
  )

  return { accessToken, refreshToken }
}

export async function clearAuthTokens(page) {
  await page.context().addCookies([
    {
      name: 'access_token',
      value: '',
      url: 'http://localhost:5173',
      expires: 0,
    },
    {
      name: 'refresh_token',
      value: '',
      url: 'http://localhost:5173',
      expires: 0,
    },
  ])

  await page.addInitScript(
    ({ clearedKey }) => {
      window.sessionStorage.setItem(clearedKey, '1')
      delete window.__TECH_DRILL_E2E_ACCESS_TOKEN__
    },
    {
      clearedKey: E2E_AUTH_CLEARED_KEY,
    }
  )
}

export async function getStoredAuthTokens(page) {
  return page.evaluate(() => ({
    access: window.__TECH_DRILL_E2E_ACCESS_TOKEN__ || null,
    refresh: window.localStorage.getItem('tech-drill.auth.refresh-token'),
  }))
}

export async function setupAuth(page, context, options = {}) {
  const { accessToken } = await setAuthTokens(page, options)

  await page.route('**/api/auth/me**', (route) => {
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 1,
        email: 'test@example.com',
        full_name: 'Test User',
        email_verified: true,
        date_joined: new Date().toISOString(),
        locale: 'ja',
        ...options.user,
      }),
    })
  })

  await page.route('**/api/auth/refresh**', (route) => {
    const cookieHeader = route.request().headers().cookie || ''
    if (!cookieHeader.includes('refresh_token=')) {
      route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'No refresh token' }),
      })
      return
    }

    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        access: createMockJwt({ exp: Math.floor(Date.now() / 1000) + 7200 }),
        refresh: 'mock-refresh-token-next',
        user: {
          id: 1,
          email: 'test@example.com',
          full_name: 'Test User',
          email_verified: true,
          date_joined: new Date().toISOString(),
          locale: 'ja',
          ...options.user,
        },
      }),
    })
  })

  await page.route('**/api/auth/logout**', (route) => {
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      headers: {
        'Set-Cookie': 'refresh_token=; Path=/api/auth/; Max-Age=0; HttpOnly; SameSite=Strict',
      },
      body: JSON.stringify({ message: 'Logged out successfully' }),
    })
  })

  return { mockToken: accessToken }
}

export async function setupAuthenticatedApi(page, context, apiHandler, options = {}) {
  const { accessToken } = await setAuthTokens(page, options)

  await page.route('**/api/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname

    if (path === '/api/csrf/' || path === '/api/csrf') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'ok' }),
      })
      return
    }

    if (/^\/api\/auth\/me\/?$/.test(path)) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 1,
          email: 'test@example.com',
          full_name: 'Test User',
          email_verified: true,
          date_joined: new Date().toISOString(),
          locale: 'ja',
          ...options.user,
        }),
      })
      return
    }

    if (/^\/api\/auth\/refresh\/?$/.test(path)) {
      const cookieHeader = request.headers().cookie || ''
      if (!cookieHeader.includes('refresh_token=')) {
        await route.fulfill({
          status: 401,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'No refresh token' }),
        })
        return
      }

      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          access: createMockJwt({ exp: Math.floor(Date.now() / 1000) + 7200 }),
          refresh: 'mock-refresh-token-next',
          user: {
            id: 1,
            email: 'test@example.com',
            full_name: 'Test User',
            email_verified: true,
            date_joined: new Date().toISOString(),
            locale: 'ja',
            ...options.user,
          },
        }),
      })
      return
    }

    if (/^\/api\/auth\/logout\/?$/.test(path)) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        headers: {
          'Set-Cookie': 'refresh_token=; Path=/api/auth/; Max-Age=0; HttpOnly; SameSite=Strict',
        },
        body: JSON.stringify({ message: 'Logged out successfully' }),
      })
      return
    }

    if (apiHandler) {
      await apiHandler(route)
      return
    }

    await route.fulfill({ status: 404, contentType: 'application/json', body: '{}' })
  })

  return { mockToken: accessToken }
}

export async function setupUnauthenticatedRoutes(page) {
  await clearAuthTokens(page)

  await page.route('**/api/**', async (route) => {
    const url = route.request().url()

    if (url.includes('/api/auth/me')) {
      await route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Not authenticated' }),
      })
      return
    }

    if (url.includes('/api/auth/refresh')) {
      await route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Refresh token is invalid' }),
      })
      return
    }

    await route.fulfill({ status: 404, contentType: 'application/json', body: '{}' })
  })
}
