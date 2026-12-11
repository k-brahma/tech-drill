import api, { apiFetch } from '$lib/api.js'

/**
 * drill API のクライアント。
 * AI 相談のみ SSE ストリーミングのため axios ではなく fetch（apiFetch）を使う。
 */
export const drillService = {
  async getSummary() {
    const response = await api.get('/drill/summary/')
    return response.data
  },

  async getTags() {
    const response = await api.get('/drill/tags/')
    return response.data
  },

  async getQuestions(params = {}) {
    const response = await api.get('/drill/questions/', { params })
    return response.data
  },

  async getQuestionByNumber(number, { markSeen = false } = {}) {
    const response = await api.get(`/drill/questions/by-number/${number}/`, {
      params: markSeen ? { mark_seen: true } : {},
    })
    return response.data
  },

  async updateQuestion(questionId, payload) {
    const response = await api.put(`/drill/questions/${questionId}/`, payload)
    return response.data
  },

  async createQuestion(payload) {
    const response = await api.post('/drill/questions/', payload)
    return response.data
  },

  async askLibrary(prompt) {
    const response = await api.post('/drill/library/ask/', { prompt })
    return response.data
  },

  async createDraftFromChat(questionId, instruction = '') {
    const payload = instruction ? { instruction } : {}
    const response = await api.post(`/drill/questions/${questionId}/draft-from-chat/`, payload)
    return response.data
  },

  async gradeAnswer(questionId, answerText) {
    const response = await api.post(`/drill/questions/${questionId}/grade/`, {
      answer_text: answerText,
    })
    return response.data
  },

  /** @param {{ tagId?: number | null, weakOnly?: boolean }} options */
  async getNextQuestion({ tagId = null, weakOnly = false } = {}) {
    const params = { weak_only: weakOnly }
    if (tagId !== null) params.tag_id = tagId
    const response = await api.get('/drill/questions/next/', { params })
    return response.data
  },

  async getAdjacentQuestion(currentNumber, direction) {
    const response = await api.get('/drill/questions/adjacent/', {
      params: { current_number: currentNumber, direction },
    })
    return response.data
  },

  /**
   * @param {{ questionId: string, result: 'correct' | 'partial' | 'wrong', sessionId?: string | null }} options
   */
  async recordAnswer({ questionId, result, sessionId = null }) {
    const payload = {
      question_id: questionId,
      result,
    }
    if (sessionId) payload.session_id = sessionId
    const response = await api.post('/drill/answers/', payload)
    return response.data
  },

  async getHistory(params = {}) {
    const response = await api.get('/drill/answers/', { params })
    return response.data
  },

  async getEncounters(params = {}) {
    const response = await api.get('/drill/encounters/', { params })
    return response.data
  },

  async getReviews(questionId, params = {}) {
    const response = await api.get(`/drill/questions/${questionId}/reviews/`, { params })
    return response.data
  },

  /**
   * @param {{ mode: 'endless' | 'set', tagId?: number | null, weakOnly?: boolean, setSize?: number | null }} options
   */
  async startSession({ mode, tagId = null, weakOnly = false, setSize = null }) {
    const response = await api.post('/drill/sessions/', {
      mode,
      tag_id: tagId,
      weak_only: weakOnly,
      set_size: setSize,
    })
    return response.data
  },

  async getSession(sessionId) {
    const response = await api.get(`/drill/sessions/${sessionId}/`)
    return response.data
  },

  async getSessionNext(sessionId) {
    const response = await api.get(`/drill/sessions/${sessionId}/next/`)
    return response.data
  },

  async getSessionAdjacent(sessionId, currentNumber, direction) {
    const response = await api.get(`/drill/sessions/${sessionId}/adjacent/`, {
      params: { current_number: currentNumber, direction },
    })
    return response.data
  },

  async completeSession(sessionId) {
    const response = await api.post(`/drill/sessions/${sessionId}/complete/`)
    return response.data
  },

  async getThread(questionId) {
    const response = await api.get(`/drill/questions/${questionId}/thread/`)
    return response.data
  },

  /**
   * AI 相談メッセージを送り、SSE ストリームを購読する。
   * 開始の失敗と ``done`` イベントの無いまま閉じたストリームは ``onError`` で知らせる。
   * ``signal`` で中断したときはどのハンドラも呼ばない。
   *
   * @param {string} questionId
   * @param {string} message
   * @param {{ onDelta?: (text: string) => void, onDone?: () => void, onError?: (message: string) => void, signal?: AbortSignal }} handlers
   */
  async streamChat(questionId, message, { onDelta, onDone, onError, signal } = {}) {
    let response
    try {
      response = await apiFetch(`/drill/questions/${questionId}/chat/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message }),
        signal,
      })
    } catch (error) {
      if (signal?.aborted) return
      console.error('SSE stream failed to start:', error)
      onError?.('AI相談の開始に失敗しました。')
      return
    }

    if (response.status === 402) {
      // 購入ダイアログは apiFetch が開く。ここでは相談欄に理由を出すだけ
      onError?.('AIクレジットが不足しています。')
      return
    }

    if (!response.ok || !response.body) {
      onError?.('AI相談の開始に失敗しました。')
      return
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    try {
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })

        // SSE イベントは空行区切り
        const events = buffer.split('\n\n')
        buffer = events.pop() ?? ''
        for (const event of events) {
          const line = event.trim()
          if (!line.startsWith('data: ')) continue
          const payload = JSON.parse(line.slice(6))
          if (payload.delta) {
            onDelta?.(payload.delta)
          } else if (payload.error) {
            onError?.(payload.error)
            return
          } else if (payload.done) {
            onDone?.()
            return
          }
        }
      }
      // done イベントの無いまま閉じたストリームは、途中で切れた応答として扱う
      onError?.('応答が途中で終わりました。')
    } catch (error) {
      if (signal?.aborted) return
      console.error('SSE stream failed:', error)
      onError?.('通信が中断されました。')
    }
  },
}
