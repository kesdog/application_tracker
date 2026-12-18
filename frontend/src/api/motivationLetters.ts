import { request } from './client'
import type { ApplicationDocument, TemplateVariable } from './types'

export interface LetterContext {
  body: string; template: string; expected_context: string
  preferences: { language: string; signature: string; tone: string }
  variables: TemplateVariable[]
}
const path = (id: string) => `/api/applications/${encodeURIComponent(id)}/motivation-letter`
const json = (body: unknown) => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
export const getMotivationLetter = (id: string) => request<LetterContext>(path(id))
export const renderMotivationLetter = (id: string, body: string) => request<{ body: string }>(path(id) + '/render', json({ body }))
export const saveMotivationLetter = (id: string, body: string, format: 'txt' | 'pdf', expected_context?: string) => request<ApplicationDocument>(path(id), json({ body, format, expected_context }), 30000)
export const generateMotivationLetter = (id: string, data: { provider: 'chatgpt' | 'claude'; model: string; body: string; language: string; instructions: string }) => request<{ body: string; expected_context: string }>(path(id) + '/generate', json(data), 120000)
export const readMotivationLetter = (id: string, documentId: string) => request<{ body: string }>(`/api/applications/${encodeURIComponent(id)}/documents/${encodeURIComponent(documentId)}/letter-text`)
