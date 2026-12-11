import api from '$lib/api.js'

export const apiKeyService = {
  async listApiKeys() {
    const response = await api.get('/auth/api-keys/')
    return response.data
  },

  async createApiKey(payload) {
    const response = await api.post('/auth/api-keys/', payload)
    return response.data
  },

  async deleteApiKey(keyId) {
    await api.delete(`/auth/api-keys/${keyId}`)
  },

  async deactivateApiKey(keyId) {
    const response = await api.patch(`/auth/api-keys/${keyId}/deactivate`)
    return response.data
  },

  async activateApiKey(keyId) {
    const response = await api.patch(`/auth/api-keys/${keyId}/activate`)
    return response.data
  },
}
