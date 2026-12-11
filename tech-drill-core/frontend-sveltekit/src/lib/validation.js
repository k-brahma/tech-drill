/**
 * バリデーションユーティリティ
 * フォーム入力値の検証を行うための共通関数群
 */

/**
 * バリデーションルールの定義
 */
export const validators = {
  /**
   * 必須チェック
   * @param {any} value - 検証する値
   * @param {string} fieldName - フィールド名
   * @returns {string|null} エラーメッセージまたはnull
   */
  required: (value, fieldName = 'この項目') => {
    if (value === null || value === undefined || value === '') {
      return `${fieldName}は必須です`
    }
    if (typeof value === 'string' && !value.trim()) {
      return `${fieldName}は必須です`
    }
    if (Array.isArray(value) && value.length === 0) {
      return `${fieldName}を選択してください`
    }
    return null
  },

  /**
   * 最小文字数チェック
   * @param {number} min - 最小文字数
   * @returns {Function} バリデーター関数
   */
  minLength:
    (min) =>
    (value, fieldName = 'この項目') => {
      if (!value) return null // 空の場合はrequiredで検証
      const length = typeof value === 'string' ? value.trim().length : value.length
      if (length < min) {
        return `${fieldName}は${min}文字以上入力してください`
      }
      return null
    },

  /**
   * 最大文字数チェック
   * @param {number} max - 最大文字数
   * @returns {Function} バリデーター関数
   */
  maxLength:
    (max) =>
    (value, fieldName = 'この項目') => {
      if (!value) return null
      const length = typeof value === 'string' ? value.length : value.length
      if (length > max) {
        return `${fieldName}は${max}文字以内で入力してください`
      }
      return null
    },

  /**
   * メールアドレス形式チェック
   * @param {string} value - 検証する値
   * @param {string} fieldName - フィールド名
   * @returns {string|null} エラーメッセージまたはnull
   */
  email: (value, fieldName = 'メールアドレス') => {
    if (!value) return null
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
    if (!emailRegex.test(value)) {
      return `${fieldName}の形式が正しくありません`
    }
    return null
  },

  /**
   * URL形式チェック
   * @param {string} value - 検証する値
   * @param {string} fieldName - フィールド名
   * @returns {string|null} エラーメッセージまたはnull
   */
  url: (value, fieldName = 'URL') => {
    if (!value) return null
    try {
      new URL(value)
      return null
    } catch {
      return `${fieldName}の形式が正しくありません`
    }
  },

  /**
   * 日付の妥当性チェック
   * @param {string} value - 検証する値
   * @param {string} fieldName - フィールド名
   * @returns {string|null} エラーメッセージまたはnull
   */
  validDate: (value, fieldName = '日付') => {
    if (!value) return null
    const date = new Date(value)
    if (isNaN(date.getTime())) {
      return `${fieldName}が正しくありません`
    }
    return null
  },

  /**
   * 日付範囲チェック（開始日時 < 終了日時）
   * @param {string} endDateField - 終了日時のフィールド名
   * @returns {Function} バリデーター関数
   */
  dateRange:
    (endDateField) =>
    (startDate, fieldName = '開始日時', formData = {}) => {
      if (!startDate || !formData[endDateField]) return null

      const start = new Date(startDate)
      const end = new Date(formData[endDateField])

      if (start >= end) {
        return `${fieldName}は終了日時より前に設定してください`
      }
      return null
    },

  /**
   * パスワード強度チェック
   * @param {string} value - 検証する値
   * @param {string} fieldName - フィールド名
   * @returns {string|null} エラーメッセージまたはnull
   */
  password: (value, fieldName = 'パスワード') => {
    if (!value) return null

    const errors = []
    if (value.length < 8) {
      errors.push('8文字以上')
    }
    if (!/[A-Z]/.test(value)) {
      errors.push('大文字を含む')
    }
    if (!/[a-z]/.test(value)) {
      errors.push('小文字を含む')
    }
    if (!/[0-9]/.test(value)) {
      errors.push('数字を含む')
    }

    if (errors.length > 0) {
      return `${fieldName}は${errors.join('、')}必要があります`
    }
    return null
  },

  /**
   * パスワード確認チェック
   * @param {string} passwordField - 元のパスワードフィールド名
   * @returns {Function} バリデーター関数
   */
  confirmPassword:
    (passwordField) =>
    (value, fieldName = 'パスワード確認', formData = {}) => {
      if (!value) return null
      if (value !== formData[passwordField]) {
        return 'パスワードが一致しません'
      }
      return null
    },

  /**
   * 数値範囲チェック
   * @param {number} min - 最小値
   * @param {number} max - 最大値
   * @returns {Function} バリデーター関数
   */
  numberRange:
    (min, max) =>
    (value, fieldName = 'この値') => {
      if (value === null || value === undefined || value === '') return null
      const num = Number(value)
      if (isNaN(num)) {
        return `${fieldName}は数値を入力してください`
      }
      if (num < min || num > max) {
        return `${fieldName}は${min}から${max}の間で入力してください`
      }
      return null
    },

  /**
   * カスタムバリデーション
   * @param {Function} validatorFn - カスタムバリデーション関数
   * @param {string} errorMessage - エラーメッセージ
   * @returns {Function} バリデーター関数
   */
  custom: (validatorFn, errorMessage) => (value, fieldName, formData) => {
    if (!validatorFn(value, formData)) {
      return errorMessage
    }
    return null
  },
}

/**
 * フォーム全体のバリデーション実行
 * @param {Object} formData - フォームデータ
 * @param {Object} rules - バリデーションルール { fieldName: [validator1, validator2, ...] }
 * @returns {Object} エラーオブジェクト { fieldName: errorMessage }
 */
export function validateForm(formData, rules) {
  const errors = {}

  for (const [fieldName, fieldRules] of Object.entries(rules)) {
    const value = formData[fieldName]

    for (const rule of fieldRules) {
      let error = null

      if (typeof rule === 'function') {
        error = rule(value, fieldName, formData)
      } else if (typeof rule === 'object' && rule.validator) {
        error = rule.validator(value, rule.fieldLabel || fieldName, formData)
      }

      if (error) {
        errors[fieldName] = error
        break // 最初のエラーのみ表示
      }
    }
  }

  return errors
}

/**
 * 単一フィールドのバリデーション実行
 * @param {any} value - 検証する値
 * @param {Array} rules - バリデーションルール配列
 * @param {string} fieldName - フィールド名
 * @param {Object} formData - フォーム全体のデータ（他フィールドとの比較用）
 * @returns {string|null} エラーメッセージまたはnull
 */
export function validateField(value, rules, fieldName = 'この項目', formData = {}) {
  for (const rule of rules) {
    let error = null

    if (typeof rule === 'function') {
      error = rule(value, fieldName, formData)
    } else if (typeof rule === 'object' && rule.validator) {
      error = rule.validator(value, rule.fieldLabel || fieldName, formData)
    }

    if (error) {
      return error
    }
  }

  return null
}

/**
 * リアルタイムバリデーション用のデバウンス付きバリデーター
 * @param {Function} validationFn - バリデーション関数
 * @param {number} delay - デバウンス遅延時間（ミリ秒）
 * @returns {Function} デバウンス付きバリデーション関数
 */
export function createDebouncedValidator(validationFn, delay = 300) {
  let timeoutId

  return (value, ...args) => {
    return new Promise((resolve) => {
      clearTimeout(timeoutId)
      timeoutId = setTimeout(() => {
        const result = validationFn(value, ...args)
        resolve(result)
      }, delay)
    })
  }
}

/**
 * よく使うバリデーションルールの組み合わせ
 */
export const commonRules = {
  // タスクタイトル
  taskTitle: [validators.required, validators.minLength(2), validators.maxLength(100)],

  // 説明文
  description: [validators.maxLength(10000)],

  // URL
  url: [validators.url],

  // メールアドレス（必須）
  emailRequired: [validators.required, validators.email],

  // パスワード（新規登録用）
  newPassword: [validators.required, validators.minLength(8), validators.password],

  // 日付範囲
  dateRangeStart: (endField) => [
    validators.required,
    validators.validDate,
    validators.dateRange(endField),
  ],

  dateRangeEnd: [validators.required, validators.validDate],
}

/**
 * バリデーションエラーを表示用に整形
 * @param {Object} errors - エラーオブジェクト
 * @returns {string} 整形されたエラーメッセージ
 */
export function formatValidationErrors(errors) {
  const errorMessages = Object.values(errors).filter(Boolean)
  if (errorMessages.length === 0) return ''
  if (errorMessages.length === 1) return errorMessages[0]
  return errorMessages.map((msg, index) => `${index + 1}. ${msg}`).join('\n')
}
