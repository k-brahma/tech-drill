/**
 * 日時処理のユーティリティ関数
 */

const ISO_LOCAL_DATETIME_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/
const FLEXIBLE_DATETIME_RE = /^(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:[T ](\d{1,2}):(\d{2}))?$/

function pad2(value) {
  return String(value).padStart(2, '0')
}

function isValidLocalDateTimeParts(year, month, day, hour = '00', minute = '00') {
  const normalizedYear = Number(year)
  const normalizedMonth = Number(month)
  const normalizedDay = Number(day)
  const normalizedHour = Number(hour)
  const normalizedMinute = Number(minute)

  if (
    !Number.isInteger(normalizedYear) ||
    !Number.isInteger(normalizedMonth) ||
    !Number.isInteger(normalizedDay) ||
    !Number.isInteger(normalizedHour) ||
    !Number.isInteger(normalizedMinute)
  ) {
    return false
  }

  if (
    normalizedMonth < 1 ||
    normalizedMonth > 12 ||
    normalizedDay < 1 ||
    normalizedDay > 31 ||
    normalizedHour < 0 ||
    normalizedHour > 23 ||
    normalizedMinute < 0 ||
    normalizedMinute > 59
  ) {
    return false
  }

  const date = new Date(
    Date.UTC(normalizedYear, normalizedMonth - 1, normalizedDay, normalizedHour, normalizedMinute)
  )

  return (
    date.getUTCFullYear() === normalizedYear &&
    date.getUTCMonth() === normalizedMonth - 1 &&
    date.getUTCDate() === normalizedDay &&
    date.getUTCHours() === normalizedHour &&
    date.getUTCMinutes() === normalizedMinute
  )
}

function getDateTimePartsInTimezone(dateInput, timeZone) {
  const date = new Date(dateInput)
  if (Number.isNaN(date.getTime())) return null

  const formatter = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    hourCycle: 'h23',
  })
  const parts = formatter.formatToParts(date)

  return {
    year: parts.find((part) => part.type === 'year')?.value ?? '',
    month: parts.find((part) => part.type === 'month')?.value ?? '',
    day: parts.find((part) => part.type === 'day')?.value ?? '',
    hour: parts.find((part) => part.type === 'hour')?.value ?? '',
    minute: parts.find((part) => part.type === 'minute')?.value ?? '',
  }
}

export function formatDateTimeWithTimeZone(value, locale, timeZone) {
  if (!value) return ''

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''

  if (!timeZone) return date.toLocaleString(locale)
  let formatted = ''
  try {
    formatted = date.toLocaleString(locale, { timeZone })
  } catch {
    return date.toLocaleString(locale)
  }

  return `${formatted} (${timeZone})`
}

/**
 * UTC時刻文字列をローカル時刻のdatetime-local形式に変換
 * @param {string} utcDateString - UTC時刻文字列
 * @returns {string} - YYYY-MM-DDTHH:mm形式の文字列
 */
export function utcToLocalDatetimeString(utcDateString, timeZone = '') {
  if (!utcDateString) return ''

  if (timeZone) {
    const parts = getDateTimePartsInTimezone(utcDateString, timeZone)
    if (!parts) return ''
    return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`
  }

  const date = new Date(utcDateString)
  if (Number.isNaN(date.getTime())) return ''
  // getTimezoneOffset()はUTCとの差を分で返す（JSTなら-540）
  const offsetMs = date.getTimezoneOffset() * 60 * 1000
  const localDate = new Date(date.getTime() - offsetMs)
  // YYYY-MM-DDTHH:mm形式に変換
  return localDate.toISOString().slice(0, 16)
}

/**
 * 固定フォーマットの日時入力を内部値へ変換
 * @param {string} value
 * @returns {string | null} - YYYY-MM-DDTHH:mm 形式、空文字、または不正時 null
 */
export function parseFixedDateTimeInput(value) {
  const text = typeof value === 'string' ? value.trim() : ''
  if (!text) return ''

  if (ISO_LOCAL_DATETIME_RE.test(text)) {
    return text
  }

  if (ISO_DATE_RE.test(text)) {
    return `${text}T00:00`
  }

  const match = text.match(FLEXIBLE_DATETIME_RE)
  if (!match) return null

  const [, year, month, day, hour = '00', minute = '00'] = match
  if (!isValidLocalDateTimeParts(year, month, day, hour, minute)) {
    return null
  }

  return `${year}-${pad2(month)}-${pad2(day)}T${pad2(hour)}:${pad2(minute)}`
}

/**
 * さまざまな日時表現をフォーム内部値へ正規化
 * @param {string} value
 * @returns {string} - YYYY-MM-DDTHH:mm形式
 */
export function normalizeDateTimeInputValue(value, timeZone = '') {
  const text = typeof value === 'string' ? value.trim() : ''
  if (!text) return ''

  const parsed = parseFixedDateTimeInput(text)
  if (parsed !== null) {
    return parsed
  }

  return utcToLocalDatetimeString(text, timeZone)
}

/**
 * 日時入力をロケール非依存の固定表示へ変換
 * @param {string} value
 * @returns {string} - yyyy/mm/dd HH:mm形式
 */
export function formatFixedDateTimeInput(value, timeZone = '') {
  const normalized = normalizeDateTimeInputValue(value, timeZone)
  if (!normalized) return ''

  const [datePart, timePart = '00:00'] = normalized.split('T')
  return `${datePart.replace(/-/g, '/')} ${timePart}`
}

/**
 * 日付範囲をフォーマット
 * @param {string} fromDt - 開始日時
 * @param {string} toDt - 終了日時
 * @returns {string} - フォーマットされた日付範囲文字列
 */
export function formatDateRange(fromDt, toDt, timeZone) {
  if (timeZone) {
    const fromParts = getDateTimePartsInTimezone(fromDt, timeZone)
    const toParts = getDateTimePartsInTimezone(toDt, timeZone)
    if (!fromParts || !toParts) return ''

    const fromDateStr = `${fromParts.year}-${fromParts.month}-${fromParts.day}`
    const toDateStr = `${toParts.year}-${toParts.month}-${toParts.day}`
    const fromTime = `${fromParts.hour}:${fromParts.minute}`
    const toTime = `${toParts.hour}:${toParts.minute}`

    if (fromDateStr === toDateStr) {
      return `${fromDateStr} ${fromTime}～${toTime}`
    }

    return `${fromDateStr} ${fromTime} ～ ${toDateStr} ${toTime}`
  }

  const fromDate = new Date(fromDt)
  const toDate = new Date(toDt)

  // タイムゾーンオフセットを考慮してローカル時刻に変換
  const offset = fromDate.getTimezoneOffset() * 60 * 1000
  const localFromDate = new Date(fromDate.getTime() - offset)
  const localToDate = new Date(toDate.getTime() - offset)

  const fromDateStr = localFromDate.toISOString().split('T')[0]
  const toDateStr = localToDate.toISOString().split('T')[0]

  const fromTime = localFromDate.toISOString().split('T')[1].slice(0, 5)
  const toTime = localToDate.toISOString().split('T')[1].slice(0, 5)

  // 同じ日付の場合
  if (fromDateStr === toDateStr) {
    return `${fromDateStr} ${fromTime}～${toTime}`
  } else {
    // 異なる日付の場合
    return `${fromDateStr} ${fromTime} ～ ${toDateStr} ${toTime}`
  }
}

/**
 * 日付を相対的な表現に変換（例：今日、昨日、3日前）
 * @param {string} dateString - 日付文字列
 * @returns {string} - 相対的な日付表現
 */
export function formatRelativeDate(dateString) {
  if (!dateString) return ''
  const date = new Date(dateString)
  const now = new Date()
  const diffMs = now.getTime() - date.getTime()

  // 未来の時刻の場合
  if (diffMs < 0) {
    return '今日'
  }

  const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24))

  if (diffDays === 0) {
    return '今日'
  } else if (diffDays === 1) {
    return '昨日'
  } else if (diffDays < 7) {
    return `${diffDays}日前`
  } else if (diffDays < 30) {
    const weeks = Math.floor(diffDays / 7)
    return `${weeks}週間前`
  } else if (diffDays < 365) {
    const months = Math.floor(diffDays / 30)
    return `${months}ヶ月前`
  } else {
    const years = Math.floor(diffDays / 365)
    return `${years}年前`
  }
}

/**
 * 時刻を詳細な相対的表現に変換（分・時間・日単位）
 * タスクカードやチャットメッセージの更新時刻表示用
 * @param {string} dateString - 日付文字列
 * @returns {string} - 相対的な時刻表現
 */
export function formatRelativeTime(dateString, locale = 'ja') {
  if (!dateString) return ''
  const date = new Date(dateString)
  const now = new Date()
  const diffMs = now.getTime() - date.getTime()
  const resolvedLocale = locale === 'en' ? 'en-US' : 'ja-JP'
  const relativeFormatter = new Intl.RelativeTimeFormat(resolvedLocale, {
    numeric: 'auto',
  })

  // 未来の時刻の場合（サーバーとクライアントの時刻差）
  if (diffMs < 0) {
    return relativeFormatter.format(0, 'second')
  }

  const diffMinutes = Math.floor(diffMs / (1000 * 60))
  const diffHours = Math.floor(diffMs / (1000 * 60 * 60))
  const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24))

  if (diffMinutes < 1) {
    return relativeFormatter.format(0, 'second')
  } else if (diffMinutes < 60) {
    return relativeFormatter.format(-diffMinutes, 'minute')
  } else if (diffHours < 24) {
    return relativeFormatter.format(-diffHours, 'hour')
  } else if (diffDays === 1) {
    return relativeFormatter.format(-1, 'day')
  } else if (diffDays < 7) {
    return relativeFormatter.format(-diffDays, 'day')
  } else {
    return date.toLocaleDateString(resolvedLocale, {
      month: 'short',
      day: 'numeric',
    })
  }
}

/**
 * 時刻を12時間形式でフォーマット
 * @param {string} dateString - 日時文字列
 * @returns {string} - AM/PM形式の時刻
 */
export function format12HourTime(dateString) {
  const date = new Date(dateString)
  const hours = date.getHours()
  const minutes = date.getMinutes()
  const ampm = hours >= 12 ? 'PM' : 'AM'
  const displayHours = hours % 12 || 12
  const displayMinutes = minutes.toString().padStart(2, '0')

  return `${displayHours}:${displayMinutes} ${ampm}`
}

/**
 * ISO形式の日時文字列を日本語形式に変換
 * @param {string} isoString - ISO形式の日時文字列
 * @returns {string} - 日本語形式の日時（例：2024年1月1日 12:34）
 */
export function formatJapaneseDateTime(isoString) {
  const date = new Date(isoString)
  const year = date.getFullYear()
  const month = date.getMonth() + 1
  const day = date.getDate()
  const hours = date.getHours().toString().padStart(2, '0')
  const minutes = date.getMinutes().toString().padStart(2, '0')

  return `${year}年${month}月${day}日 ${hours}:${minutes}`
}
