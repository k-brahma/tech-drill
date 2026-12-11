function isFetchNetworkFailure(error) {
  const message = error?.message || ''
  return (
    error?.name === 'TypeError' &&
    /Failed to fetch|Load failed|NetworkError when attempting to fetch resource/i.test(message)
  )
}

/**
 * APIエラーをユーザーフレンドリーなメッセージに変換する
 * @param {Error|any} error - エラーオブジェクト
 * @returns {string} ユーザー向けエラーメッセージ
 */
export function getErrorMessage(error) {
  // ネットワークエラー
  if (
    error.code === 'ERR_NETWORK' ||
    error.message === 'Network Error' ||
    isFetchNetworkFailure(error)
  ) {
    return 'サーバが応答しません。しばらく待ってからもう一度お試しください。'
  }

  // HTTPステータスコードによる分岐
  const status = error.response?.status

  if (status === 502 || status === 503 || status === 504) {
    return 'サーバーに接続できません。しばらく経ってからもう一度お試しください。'
  }

  if (status === 500) {
    return 'サーバーエラーが発生しました。しばらく経ってからもう一度お試しください。'
  }

  if (status === 404) {
    return '指定されたリソースが見つかりません。'
  }

  if (status === 402) {
    const detail = error.response?.data?.detail
    if (
      detail?.code === 'insufficient_credits' ||
      error.response?.data?.code === 'insufficient_credits'
    ) {
      return 'クレジット残高が不足しています。クレジットを購入してください。'
    }
    return '支払いまたはクレジット残高の確認が必要です。'
  }

  if (status === 403) {
    return 'このアクションを実行する権限がありません。'
  }

  if (status === 401) {
    return 'ログインが必要です。再度ログインしてください。'
  }

  if (status === 400) {
    // バリデーションエラーの場合は詳細メッセージを使用
    const detail = error.response?.data?.detail
    if (detail) {
      // 日本語のエラーメッセージはそのまま使用
      if (/[\u3000-\u303f\u3040-\u309f\u30a0-\u30ff\u4e00-\u9faf]/.test(detail)) {
        return detail
      }
      // 英語のエラーメッセージは翻訳
      return translateCommonErrors(detail)
    }
    return '入力内容に誤りがあります。確認してもう一度お試しください。'
  }

  if (status === 429) {
    return 'リクエストが多すぎます。しばらく待ってからもう一度お試しください。'
  }

  // APIからの詳細メッセージがある場合
  const apiMessage =
    error.response?.data?.detail || error.response?.data?.message || error.response?.data?.error

  if (apiMessage) {
    // 日本語のメッセージはそのまま返す
    if (/[\u3000-\u303f\u3040-\u309f\u30a0-\u30ff\u4e00-\u9faf]/.test(apiMessage)) {
      return apiMessage
    }
    // 英語のメッセージは翻訳を試みる
    return translateCommonErrors(apiMessage)
  }

  if (error.message) {
    return translateCommonErrors(error.message)
  }

  // タイムアウトエラー
  if (error.code === 'ECONNABORTED' || error.message?.includes('timeout')) {
    return '接続がタイムアウトしました。もう一度お試しください。'
  }

  // デフォルトメッセージ
  return 'エラーが発生しました。もう一度お試しください。'
}

/**
 * よくある英語のエラーメッセージを日本語に翻訳
 * @param {string} message - 英語のエラーメッセージ
 * @returns {string} 日本語のエラーメッセージ
 */
function translateCommonErrors(message) {
  const translations = {
    'Invalid credentials': 'メールアドレスまたはパスワードが正しくありません',
    'Account is inactive': 'このアカウントは現在利用できません',
    'Please verify your email before logging in':
      'メール確認が完了していません。確認メールのリンクを開いてからログインしてください',
    'User not found': 'ユーザーが見つかりません',
    'Email already exists': 'このメールアドレスは既に登録されています',
    'Invalid email': 'メールアドレスの形式が正しくありません',
    'Password too weak': 'パスワードが弱すぎます。より複雑なパスワードを設定してください',
    'Password must be at least': 'パスワードは最低',
    characters: '文字以上必要です',
    'Field is required': '必須項目です',
    'Invalid date': '日付が正しくありません',
    'Start date must be before end date': '開始日時は終了日時より前である必要があります',
    'Invalid code': 'コードが正しくありません',
    'Invalid verification code': '認証コードが正しくありません',
    'Code expired': 'コードの有効期限が切れています',
    'Too many attempts': '試行回数が多すぎます。しばらく待ってからもう一度お試しください',
    'Too many attempts. Please login again': '試行回数が多すぎます。ログインからやり直してください',
    'Session expired': 'セッションの有効期限が切れました。再度ログインしてください',
    'Invalid token': 'トークンが無効です。再度ログインしてください',
    'Invalid or expired token': '認証の有効期限が切れました。ログインからやり直してください',
    'Invalid request': '認証の有効期限が切れました。ログインからやり直してください',
    'File too large': 'ファイルサイズが大きすぎます',
    'Invalid file type': 'ファイル形式が正しくありません',
    'Upload failed': 'アップロードに失敗しました',
    'Delete failed': '削除に失敗しました',
    'Update failed': '更新に失敗しました',
    'Create failed': '作成に失敗しました',
    'Not found': '見つかりません',
    'Permission denied': 'アクセス権限がありません',
    'Already exists': '既に存在します',
    'Cannot be empty': '空にすることはできません',
    'Invalid format': '形式が正しくありません',
    'Connection refused': '接続が拒否されました',
    'Service unavailable': 'サービスが利用できません',
    'Database error': 'データベースエラーが発生しました',
    'Internal server error': 'サーバー内部エラーが発生しました',
    'No authorization code received':
      'Google から認証結果を受け取れませんでした。ログインをやり直してください',
    'Please allow popups for this site to use Google login':
      'Google ログインを使うには、このサイトのポップアップを許可してください',
    'Failed to open Google login': 'Google ログイン画面を開けませんでした',
    'Failed to initiate Google login':
      'Google ログインを開始できませんでした。しばらく待ってからもう一度お試しください',
    'Failed to process OAuth response': 'Google ログインを完了できませんでした',
    'Failed to complete Google login': 'Google ログインを完了できませんでした',
    'Failed to complete Google authentication': 'Google ログインを完了できませんでした',
    'Authentication error': '認証エラーが発生しました',
    'Google OAuth not configured': 'Google ログインを現在利用できません',
  }

  // 完全一致する翻訳がある場合
  if (translations[message]) {
    return translations[message]
  }

  // 部分一致する翻訳を探す
  for (const [key, value] of Object.entries(translations)) {
    if (message.toLowerCase().includes(key.toLowerCase())) {
      return value
    }
  }

  // 翻訳が見つからない場合は元のメッセージを返す
  return message
}

/**
 * エラーオブジェクトからHTTPステータスコードを取得
 * @param {Error|any} error - エラーオブジェクト
 * @returns {number|null} HTTPステータスコード
 */
export function getErrorStatus(error) {
  return error.response?.status || null
}

/**
 * エラーが認証エラーかどうかを判定
 * @param {Error|any} error - エラーオブジェクト
 * @returns {boolean} 認証エラーの場合true
 */
export function isAuthError(error) {
  const status = getErrorStatus(error)
  return status === 401 || status === 403
}

/**
 * エラーがネットワークエラーかどうかを判定
 * @param {Error|any} error - エラーオブジェクト
 * @returns {boolean} ネットワークエラーの場合true
 */
export function isNetworkError(error) {
  const status = getErrorStatus(error)
  return (
    error.code === 'ERR_NETWORK' ||
    error.message === 'Network Error' ||
    isFetchNetworkFailure(error) ||
    status === 502 ||
    status === 503 ||
    status === 504
  )
}

/**
 * エラーがサーバーエラーかどうかを判定
 * @param {Error|any} error - エラーオブジェクト
 * @returns {boolean} サーバーエラーの場合true
 */
export function isServerError(error) {
  const status = getErrorStatus(error)
  if (status == null) return false
  return status >= 500 && status < 600
}

/**
 * エラーがバリデーションエラーかどうかを判定
 * @param {Error|any} error - エラーオブジェクト
 * @returns {boolean} バリデーションエラーの場合true
 */
export function isValidationError(error) {
  const status = getErrorStatus(error)
  return status === 400 || status === 422
}

/**
 * エラーハンドリングのためのヘルパー関数
 * try-catchブロックを簡潔に書くためのユーティリティ
 * @param {Function} asyncFn - 実行する非同期関数
 * @param {{ onError?: Function, showError?: boolean, defaultMessage?: string }} [options] - オプション設定
 * @returns {Promise<any>} 実行結果またはnull
 */
export async function handleAsync(asyncFn, options = {}) {
  const opts = options
  const { onError = null, showError = true, defaultMessage = null } = opts

  try {
    return await asyncFn()
  } catch (error) {
    // エラーメッセージの取得
    const message = defaultMessage || getErrorMessage(error)

    // カスタムエラーハンドラーがある場合は実行
    if (onError) {
      onError(error, message)
    }

    // エラーをコンソールに出力
    console.error('Error occurred:', error)

    // エラーメッセージを返す（呼び出し側で使用可能）
    if (showError) {
      return { error: message }
    }

    return null
  }
}

/**
 * フォーム送信用のエラーハンドリングラッパー
 * @param {Function} submitFn - フォーム送信関数
 * @param {Object} options - オプション設定
 * @returns {Promise<any>}
 */
export async function handleFormSubmit(submitFn, options = {}) {
  const { onSuccess = null, onError = null, loadingState = null } = options

  // ローディング状態の設定
  if (loadingState) {
    loadingState.set(true)
  }

  try {
    const result = await submitFn()

    // 成功時のコールバック
    if (onSuccess) {
      onSuccess(result)
    }

    return { success: true, data: result }
  } catch (error) {
    const message = getErrorMessage(error)

    // エラー時のコールバック
    if (onError) {
      onError(error, message)
    }

    return { success: false, error: message }
  } finally {
    // ローディング状態のリセット
    if (loadingState) {
      loadingState.set(false)
    }
  }
}
