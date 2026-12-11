<script>
  import api from '$lib/api'
  import { getErrorMessage } from '$lib/errorHandler'
  import { user as authUser } from '$lib/auth.js'
  import { t, uiLocale } from '$lib/i18n.js'

  let { user = $bindable() } = $props()

  let editing = $state(false)
  let saving = $state(false)
  let error = $state('')
  let success = $state('')

  let editForm = $state({
    full_name: '',
    timezone: '',
    locale: 'ja',
  })

  const locales = [
    { value: 'ja', label: '日本語' },
    { value: 'en', label: 'English' },
  ]

  // タイムゾーンの選択肢（主要都市別）
  const timezones = [
    // アジア・太平洋
    { value: 'Pacific/Auckland', label: 'Pacific/Auckland (UTC+12/+13)' },
    { value: 'Pacific/Fiji', label: 'Pacific/Fiji (UTC+12/+13)' },
    { value: 'Australia/Sydney', label: 'Australia/Sydney (UTC+10/+11)' },
    { value: 'Australia/Melbourne', label: 'Australia/Melbourne (UTC+10/+11)' },
    { value: 'Australia/Brisbane', label: 'Australia/Brisbane (UTC+10)' },
    { value: 'Pacific/Port_Moresby', label: 'Pacific/Port_Moresby (UTC+10)' },
    { value: 'Australia/Darwin', label: 'Australia/Darwin (UTC+9:30)' },
    { value: 'Australia/Adelaide', label: 'Australia/Adelaide (UTC+9:30/+10:30)' },
    { value: 'Asia/Seoul', label: 'Asia/Seoul (UTC+9)' },
    { value: 'Asia/Tokyo', label: 'Asia/Tokyo (UTC+9)' },
    { value: 'Asia/Yakutsk', label: 'Asia/Yakutsk (UTC+9)' },
    { value: 'Australia/Perth', label: 'Australia/Perth (UTC+8)' },
    { value: 'Asia/Shanghai', label: 'Asia/Shanghai (UTC+8)' },
    { value: 'Asia/Hong_Kong', label: 'Asia/Hong_Kong (UTC+8)' },
    { value: 'Asia/Taipei', label: 'Asia/Taipei (UTC+8)' },
    { value: 'Asia/Singapore', label: 'Asia/Singapore (UTC+8)' },
    { value: 'Asia/Manila', label: 'Asia/Manila (UTC+8)' },
    { value: 'Asia/Kuala_Lumpur', label: 'Asia/Kuala_Lumpur (UTC+8)' },
    { value: 'Asia/Jakarta', label: 'Asia/Jakarta (UTC+7)' },
    { value: 'Asia/Bangkok', label: 'Asia/Bangkok (UTC+7)' },
    { value: 'Asia/Ho_Chi_Minh', label: 'Asia/Ho_Chi_Minh (UTC+7)' },
    { value: 'Asia/Phnom_Penh', label: 'Asia/Phnom_Penh (UTC+7)' },
    { value: 'Asia/Yangon', label: 'Asia/Yangon (UTC+6:30)' },
    { value: 'Asia/Dhaka', label: 'Asia/Dhaka (UTC+6)' },
    { value: 'Asia/Almaty', label: 'Asia/Almaty (UTC+6)' },
    { value: 'Asia/Kathmandu', label: 'Asia/Kathmandu (UTC+5:45)' },
    { value: 'Asia/Kolkata', label: 'Asia/Kolkata (UTC+5:30)' },
    { value: 'Asia/Colombo', label: 'Asia/Colombo (UTC+5:30)' },
    { value: 'Asia/Karachi', label: 'Asia/Karachi (UTC+5)' },
    { value: 'Asia/Tashkent', label: 'Asia/Tashkent (UTC+5)' },
    { value: 'Asia/Dubai', label: 'Asia/Dubai (UTC+4)' },
    { value: 'Asia/Tbilisi', label: 'Asia/Tbilisi (UTC+4)' },
    { value: 'Asia/Tehran', label: 'Asia/Tehran (UTC+3:30/+4:30)' },
    { value: 'Europe/Moscow', label: 'Europe/Moscow (UTC+3)' },
    { value: 'Asia/Riyadh', label: 'Asia/Riyadh (UTC+3)' },
    { value: 'Africa/Nairobi', label: 'Africa/Nairobi (UTC+3)' },
    { value: 'Asia/Istanbul', label: 'Asia/Istanbul (UTC+3)' },

    // ヨーロッパ・アフリカ
    { value: 'Europe/Athens', label: 'Europe/Athens (UTC+2/+3)' },
    { value: 'Europe/Helsinki', label: 'Europe/Helsinki (UTC+2/+3)' },
    { value: 'Africa/Cairo', label: 'Africa/Cairo (UTC+2)' },
    { value: 'Africa/Johannesburg', label: 'Africa/Johannesburg (UTC+2)' },
    { value: 'Europe/Paris', label: 'Europe/Paris (UTC+1/+2)' },
    { value: 'Europe/Berlin', label: 'Europe/Berlin (UTC+1/+2)' },
    { value: 'Europe/Rome', label: 'Europe/Rome (UTC+1/+2)' },
    { value: 'Europe/Madrid', label: 'Europe/Madrid (UTC+1/+2)' },
    { value: 'Europe/Amsterdam', label: 'Europe/Amsterdam (UTC+1/+2)' },
    { value: 'Europe/Brussels', label: 'Europe/Brussels (UTC+1/+2)' },
    { value: 'Europe/Vienna', label: 'Europe/Vienna (UTC+1/+2)' },
    { value: 'Europe/Stockholm', label: 'Europe/Stockholm (UTC+1/+2)' },
    { value: 'Europe/Warsaw', label: 'Europe/Warsaw (UTC+1/+2)' },
    { value: 'Africa/Lagos', label: 'Africa/Lagos (UTC+1)' },
    { value: 'Europe/London', label: 'Europe/London (UTC+0/+1)' },
    { value: 'Europe/Dublin', label: 'Europe/Dublin (UTC+0/+1)' },
    { value: 'Europe/Lisbon', label: 'Europe/Lisbon (UTC+0/+1)' },
    { value: 'Africa/Casablanca', label: 'Africa/Casablanca (UTC+0/+1)' },
    { value: 'Atlantic/Reykjavik', label: 'Atlantic/Reykjavik (UTC+0)' },

    // 南北アメリカ
    { value: 'Atlantic/Azores', label: 'Atlantic/Azores (UTC-1/+0)' },
    { value: 'America/Sao_Paulo', label: 'America/Sao_Paulo (UTC-3/-2)' },
    { value: 'America/Buenos_Aires', label: 'America/Buenos_Aires (UTC-3)' },
    { value: 'America/Santiago', label: 'America/Santiago (UTC-4/-3)' },
    { value: 'America/Halifax', label: 'America/Halifax (UTC-4/-3)' },
    { value: 'America/Caracas', label: 'America/Caracas (UTC-4)' },
    { value: 'America/New_York', label: 'America/New_York (UTC-5/-4)' },
    { value: 'America/Toronto', label: 'America/Toronto (UTC-5/-4)' },
    { value: 'America/Lima', label: 'America/Lima (UTC-5)' },
    { value: 'America/Bogota', label: 'America/Bogota (UTC-5)' },
    { value: 'America/Chicago', label: 'America/Chicago (UTC-6/-5)' },
    { value: 'America/Mexico_City', label: 'America/Mexico_City (UTC-6/-5)' },
    { value: 'America/Guatemala', label: 'America/Guatemala (UTC-6)' },
    { value: 'America/Denver', label: 'America/Denver (UTC-7/-6)' },
    { value: 'America/Phoenix', label: 'America/Phoenix (UTC-7)' },
    { value: 'America/Los_Angeles', label: 'America/Los_Angeles (UTC-8/-7)' },
    { value: 'America/Vancouver', label: 'America/Vancouver (UTC-8/-7)' },
    { value: 'America/Tijuana', label: 'America/Tijuana (UTC-8/-7)' },
    { value: 'America/Anchorage', label: 'America/Anchorage (UTC-9/-8)' },
    { value: 'Pacific/Honolulu', label: 'Pacific/Honolulu (UTC-10)' },
    { value: 'Pacific/Midway', label: 'Pacific/Midway (UTC-11)' },
  ]

  function startEdit() {
    editForm.full_name = user.full_name || ''
    editForm.timezone = user.timezone || 'Asia/Tokyo'
    editForm.locale = user.locale || 'ja'
    editing = true
    error = ''
    success = ''
  }

  function cancelEdit() {
    editing = false
    error = ''
  }

  async function saveProfile() {
    error = ''
    success = ''
    saving = true

    try {
      const response = await api.patch('/auth/me', {
        full_name: editForm.full_name,
        timezone: editForm.timezone,
        locale: editForm.locale,
      })

      // ユーザー情報を更新
      user = response.data
      authUser.set(response.data)
      editing = false
      success = t(response.data.locale || 'ja', 'account.updated')

      // 3秒後に成功メッセージを消す
      setTimeout(() => {
        success = ''
      }, 3000)
    } catch (err) {
      error = getErrorMessage(err)
    } finally {
      saving = false
    }
  }
</script>

<div class="security-card">
  <div class="card-header">
    <h2>{t($uiLocale, 'account.accountInfo')}</h2>
    {#if !editing}
      <button class="edit-button" onclick={startEdit}>{t($uiLocale, 'common.edit')}</button>
    {/if}
  </div>

  <div class="card-content">
    {#if error}
      <div class="error-message">{error}</div>
    {/if}

    {#if success}
      <div class="success-message">{success}</div>
    {/if}

    {#if editing}
      <form
        onsubmit={(e) => {
          e.preventDefault()
          saveProfile()
        }}
        class="edit-form"
      >
        <div class="form-group">
          <label for="email">{t($uiLocale, 'account.email')}</label>
          <input type="email" id="email" value={user.email} disabled class="form-input disabled" />
          <p class="help-text">{t($uiLocale, 'account.emailFixed')}</p>
        </div>

        <div class="form-group">
          <label for="full_name">{t($uiLocale, 'account.userName')}</label>
          <input
            type="text"
            id="full_name"
            bind:value={editForm.full_name}
            placeholder={t($uiLocale, 'account.enterName')}
            class="form-input"
          />
        </div>

        <div class="form-group">
          <label for="timezone">{t($uiLocale, 'account.timezone')}</label>
          <select id="timezone" bind:value={editForm.timezone} class="form-input">
            {#each timezones as tz}
              <option value={tz.value}>{tz.label}</option>
            {/each}
          </select>
          <p class="help-text">{t($uiLocale, 'account.timezoneHelp')}</p>
        </div>

        <div class="form-group">
          <label for="locale">{t($uiLocale, 'account.uiLocale')}</label>
          <select id="locale" bind:value={editForm.locale} class="form-input">
            {#each locales as locale}
              <option value={locale.value}>{locale.label}</option>
            {/each}
          </select>
          <p class="help-text">{t($uiLocale, 'account.localeHelp')}</p>
        </div>

        <div class="form-actions">
          <button type="button" class="button-secondary" onclick={cancelEdit} disabled={saving}>
            {t($uiLocale, 'common.cancel')}
          </button>
          <button type="submit" class="button-primary" disabled={saving}>
            {saving ? t($uiLocale, 'common.saving') : t($uiLocale, 'common.save')}
          </button>
        </div>
      </form>
    {:else}
      <div class="account-info">
        <div class="info-row">
          <span class="info-label">{t($uiLocale, 'account.email')}:</span>
          <span class="info-value">{user.email}</span>
        </div>
        <div class="info-row">
          <span class="info-label">{t($uiLocale, 'account.userName')}:</span>
          <span class="info-value">{user.full_name || t($uiLocale, 'account.unset')}</span>
        </div>
        <div class="info-row">
          <span class="info-label">{t($uiLocale, 'account.timezone')}:</span>
          <span class="info-value">
            {#if user.timezone}
              {timezones.find((tz) => tz.value === user.timezone)?.label || user.timezone}
            {:else}
              {t($uiLocale, 'account.unset')}
            {/if}
          </span>
        </div>
        <div class="info-row">
          <span class="info-label">{t($uiLocale, 'account.uiLocale')}:</span>
          <span class="info-value">
            {locales.find((locale) => locale.value === user.locale)?.label || '日本語'}
          </span>
        </div>
      </div>
    {/if}
  </div>
</div>

<style>
  .security-card {
    background: white;
    border: 1px solid var(--border-color, #e5e7eb);
    border-radius: 0.5rem;
    overflow: hidden;
    margin-bottom: 1.5rem;
  }

  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 1.25rem 1.5rem;
    background-color: var(--bg-secondary, #f9fafb);
    border-bottom: 1px solid var(--border-color, #e5e7eb);
  }

  .card-header h2 {
    font-size: 1.125rem;
    font-weight: 600;
    color: var(--text-primary, #1f2937);
    margin: 0;
  }

  .card-content {
    padding: 1.5rem;
  }

  .account-info {
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .info-row {
    display: flex;
    align-items: center;
    gap: 1rem;
    padding: 0.5rem 0;
    border-bottom: 1px solid var(--border-color, #e5e7eb);
  }

  .info-row:last-child {
    border-bottom: none;
  }

  .info-label {
    font-weight: 500;
    color: var(--text-secondary, #6b7280);
    min-width: 120px;
    font-size: 0.875rem;
  }

  .info-value {
    color: var(--text-primary, #1f2937);
    font-size: 0.875rem;
    word-break: break-all;
  }

  .edit-button {
    padding: 0.375rem 0.75rem;
    font-size: 0.875rem;
    background-color: var(--primary-color, #3b82f6);
    color: white;
    border: none;
    border-radius: 0.375rem;
    cursor: pointer;
    transition: background-color 0.2s;
  }

  .edit-button:hover {
    background-color: var(--primary-hover, #2563eb);
  }

  .edit-form {
    display: flex;
    flex-direction: column;
    gap: 1.25rem;
  }

  .form-group {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .form-group label {
    font-weight: 500;
    color: var(--text-primary, #1f2937);
    font-size: 0.875rem;
  }

  .form-input {
    padding: 0.5rem 0.75rem;
    font-size: 0.875rem;
    border: 1px solid var(--border-color, #e5e7eb);
    border-radius: 0.375rem;
    transition: border-color 0.2s;
  }

  .form-input:focus {
    outline: none;
    border-color: var(--primary-color, #3b82f6);
    box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1);
  }

  .form-input.disabled {
    background-color: var(--bg-secondary, #f9fafb);
    cursor: not-allowed;
  }

  .help-text {
    font-size: 0.75rem;
    color: var(--text-secondary, #6b7280);
    margin: 0;
  }

  .form-actions {
    display: flex;
    gap: 0.75rem;
    justify-content: flex-end;
    margin-top: 0.5rem;
  }

  .button-primary,
  .button-secondary {
    padding: 0.5rem 1rem;
    font-size: 0.875rem;
    border: none;
    border-radius: 0.375rem;
    cursor: pointer;
    transition: all 0.2s;
  }

  .button-primary {
    background-color: var(--primary-color, #3b82f6);
    color: white;
  }

  .button-primary:hover:not(:disabled) {
    background-color: var(--primary-hover, #2563eb);
  }

  .button-secondary {
    background-color: white;
    color: var(--text-primary, #1f2937);
    border: 1px solid var(--border-color, #e5e7eb);
  }

  .button-secondary:hover:not(:disabled) {
    background-color: var(--bg-secondary, #f9fafb);
  }

  .button-primary:disabled,
  .button-secondary:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .error-message,
  .success-message {
    padding: 0.75rem 1rem;
    border-radius: 0.375rem;
    font-size: 0.875rem;
    margin-bottom: 1rem;
  }

  .error-message {
    background-color: #fee;
    color: #dc2626;
    border: 1px solid #fecaca;
  }

  .success-message {
    background-color: #f0fdf4;
    color: #16a34a;
    border: 1px solid #86efac;
  }

  @media (max-width: 640px) {
    .card-header {
      flex-direction: column;
      align-items: stretch;
      gap: 0.75rem;
    }

    .edit-button {
      width: 100%;
      box-sizing: border-box;
    }
  }
</style>
