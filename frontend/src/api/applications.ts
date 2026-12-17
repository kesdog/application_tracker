/** Applications API adapter. */
import type { ApplicationCreate, Application, ApplicationFilters, OutcomeReviewPage, PostingCheckResult, PostingReviewPlan, PostingReviewInput, ApplicationSyncStatus, DraftResult, GeneralResume, ApplicationUpdate } from './types'
import { request } from './client'

export interface ContactSuggestion {
  id: string; company: string; contact_name: string | null; contact_email: string | null
  phone_number: string | null; contact_type: 'EMAIL' | 'PHONE'; source_url: string | null; requires_review: boolean
}
export const getContactSuggestions = () => request<ContactSuggestion[]>('/api/applications/contact-suggestions')

export const getApplicationSync = (): Promise<ApplicationSyncStatus> => request('/api/applications/sync/status')

export const startApplicationSync = (data?: { lookback_months?: number; include_publicity?: boolean }): Promise<ApplicationSyncStatus> => request('/api/applications/sync', {
  method: 'POST', ...(data ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) } : {}),
})

export function draftEmailFollowup(applicationId: string, followupId: string, content: string, expected_revision?: number, operation_id: string = crypto.randomUUID()): Promise<DraftResult> {
  return request(`/api/applications/${encodeURIComponent(applicationId)}/followups/${encodeURIComponent(followupId)}/draft`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content, expected_revision, operation_id }),
  })
}

export const getGeneralResume = () => request<GeneralResume | null>('/api/settings/general-resume')

export const uploadGeneralResume = (file: File) => { const body = new FormData(); body.set('file', file); return request<GeneralResume>('/api/settings/general-resume', { method: 'POST', body }, 30000) }

export const deleteGeneralResume = () => request<{ removed: boolean }>('/api/settings/general-resume', { method: 'DELETE' })

export const getOutcomeReviews = (page = 1): Promise<OutcomeReviewPage> => request(`/api/followups/reviews?page=${page}&page_size=20`)

export function listApplications(filters: ApplicationFilters = {}): Promise<Application[]> {
  const params = filterParams(filters)
  const query = params.toString()
  return request(`/api/applications${query ? `?${query}` : ''}`)
}

function filterParams(filters: ApplicationFilters): URLSearchParams {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value)
  return params
}

export function applicationExportUrl(format: 'csv' | 'xlsx', filters: ApplicationFilters = {}): string {
  const query = filterParams(filters).toString()
  return `/api/exports/applications.${format}${query ? `?${query}` : ''}`
}

export function documentContentUrl(applicationId: string, documentId: string): string {
  return `/api/applications/${encodeURIComponent(applicationId)}/documents/${encodeURIComponent(documentId)}/content`
}

export function getApplication(id: string): Promise<Application> {
  return request(`/api/applications/${encodeURIComponent(id)}`)
}

export function updateApplication(id: string, data: ApplicationUpdate): Promise<Application> {
  return request(`/api/applications/${encodeURIComponent(id)}`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  })
}

export function checkPosting(id: string): Promise<PostingCheckResult> {
  return request(`/api/applications/${encodeURIComponent(id)}/check-posting`, { method: 'POST' })
}

export function getPostingReview(id: string): Promise<PostingReviewPlan> {
  return request(`/api/applications/${encodeURIComponent(id)}/posting-review`)
}

export function recordPostingReview(id: string, review: PostingReviewInput): Promise<PostingCheckResult> {
  return request(`/api/applications/${encodeURIComponent(id)}/posting-review`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(review) })
}

export function deleteApplication(id: string): Promise<void> {
  return request(`/api/applications/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

export function createApplication(data: ApplicationCreate): Promise<Application> {
  return request('/api/applications', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
}

export function validateContact(data: { contact_email: string | null; phone_number: string | null }): Promise<{ contact_email: string | null; phone_number: string | null }> {
  return request('/api/contact-validation', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
}
