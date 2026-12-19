// Every call to the backend goes through this file.
const BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const KEY = import.meta.env.VITE_API_KEY || ''

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) }
  if (KEY) headers['X-API-Key'] = KEY
  const response = await fetch(BASE + path, { ...options, headers })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(typeof body.detail === 'string' ? body.detail : `HTTP ${response.status}`)
  }
  return response.json()
}

export function uploadFiles(files) {
  const form = new FormData()
  for (const file of files) form.append('files', file)
  return request('/documents', { method: 'POST', body: form })
}

export function listDocuments(filters) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) {
    if (value !== '' && value !== null && value !== undefined) params.set(key, value)
  }
  return request(`/documents?${params}`)
}

export const getDocument = (id) => request(`/documents/${id}`)
export const getDocumentText = (id) => request(`/documents/${id}/text`)
export const reprocessDocument = (id) => request(`/documents/${id}/reprocess`, { method: 'POST' })

export function correctDocument(id, fields) {
  return request(`/documents/${id}/extraction`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ fields }),
  })
}

export function search(q, mode) {
  return request(`/search?${new URLSearchParams({ q, mode })}`)
}
