/** Recipients API adapter. */
import type { FollowUp, RecipientJob, RecipientState, RecipientQueue, RecipientPageDetail, RecipientPageList } from './types'
import { request } from './client'

export const pauseRecipientQueue = (): Promise<RecipientQueue> => request('/api/recipients/pause', { method: 'POST' })

export const resumeRecipientQueue = (): Promise<RecipientQueue> => request('/api/recipients/resume', { method: 'POST' })

export const pauseRecipientSearch = (id: string): Promise<RecipientJob> => request(`/api/applications/${encodeURIComponent(id)}/recipients/pause`, { method: 'POST' })

export const prioritizeRecipientSearch = (id: string): Promise<RecipientJob> => request(`/api/applications/${encodeURIComponent(id)}/recipients/prioritize`, { method: 'POST' })

export const getRecipientState = (id: string): Promise<RecipientState> => request(`/api/applications/${encodeURIComponent(id)}/recipients`)

export const fetchRecipients = (id: string, refreshPages = false): Promise<RecipientJob> => request(`/api/applications/${encodeURIComponent(id)}/recipients/fetch`, { method: 'POST', ...(refreshPages ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh_pages: true }) } : {}) })

export const getRecipientPages = (applicationId: string, page = 1): Promise<RecipientPageList> => request('/api/recipients/pages?' + new URLSearchParams({ application_id: applicationId, page: String(page), page_size: '10' }))

export const getRecipientPage = (id: string, applicationId: string): Promise<RecipientPageDetail> => request('/api/recipients/pages/' + encodeURIComponent(id) + '?' + new URLSearchParams({ application_id: applicationId }))

export const getRecipientQueue = (): Promise<RecipientQueue> => request('/api/recipients/queue')

export const fetchMissingRecipients = (): Promise<{ queued: number; applications: number; concurrency_limit: number }> => request('/api/recipients/queue-missing', { method: 'POST' })

export const chooseRecipient = (appId: string, followupId: string, candidateId: string, revision: number): Promise<FollowUp> => request(`/api/applications/${encodeURIComponent(appId)}/followups/${encodeURIComponent(followupId)}/recipient`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ candidate_id: candidateId, expected_revision: revision }) })
