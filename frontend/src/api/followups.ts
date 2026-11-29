/** Followups API adapter. */
import type { Task, FollowUpInput, Customization, FollowUp, FollowUpChanges, TemplateVariable, GeneralSettings, TemplatePreview, MessageProposal, FollowUpMessageVersions, FollowUpPage, FollowUpAIResult, DraftResult, FollowUpNotice, GeneratedFollowUp } from './types'
import { request } from './client'
import { writeChild } from './client'

export const changeFollowUpLanguage = (language: 'en' | 'fr', rewrite_existing: boolean, expected_revision: number) => request<{ settings: GeneralSettings; rewritten: number }>('/api/settings/general/language', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ language, rewrite_existing, expected_revision }) })

const followUpPath = (appId: string, id: string) => `/api/applications/${encodeURIComponent(appId)}/followups/${encodeURIComponent(id)}`

export const getFollowUpMessageVersions = (appId: string, id: string) => request<FollowUpMessageVersions>(followUpPath(appId, id) + '/versions')

export const switchFollowUpLanguage = (appId: string, id: string, language: string, expected_revision: number) => request<FollowUp>(followUpPath(appId, id) + '/language', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ language, expected_revision }) })

export const restoreFollowUpMessageVersion = (appId: string, id: string, versionId: string, expected_revision: number) => request<FollowUp>(followUpPath(appId, id) + '/versions/' + encodeURIComponent(versionId) + '/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ expected_revision }) })

export const draftSavedFollowUp = (id: string, followupId: string, revision: number): Promise<DraftResult> =>
  request(`/api/applications/${encodeURIComponent(id)}/followups/${encodeURIComponent(followupId)}/draft`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ expected_revision: revision }),
  })

export const createFollowUp = (id: string, data: FollowUpInput) => writeChild<FollowUp>(id, 'followups', data)

export const updateFollowUp = (id: string, followupId: string, data: FollowUpChanges) => writeChild<FollowUp>(id, 'followups', data, followupId)

export const getGeneralSettings = (): Promise<GeneralSettings> => request('/api/settings/general')

export function saveGeneralSettings(data: GeneralSettings): Promise<GeneralSettings> {
  const { revision, ...values } = data
  return request('/api/settings/general', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...values, expected_revision: revision }) })
}

export const getTemplateVariables = (): Promise<TemplateVariable[]> => request('/api/followups/variables')

export const getFollowUpAgentStatus = (): Promise<{ active: boolean; can_draft: boolean }> => request('/api/followups/agent-status')

export const getRenderedFollowUp = (id: string, followupId: string): Promise<TemplatePreview & { revision: number }> => request(`/api/applications/${encodeURIComponent(id)}/followups/${encodeURIComponent(followupId)}/rendered-message`)

export const queueFollowUpDraft = (id: string, followupId: string, revision: number): Promise<Task> => request(`/api/applications/${encodeURIComponent(id)}/followups/${encodeURIComponent(followupId)}/draft-task`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ expected_revision: revision }) })

export const previewTemplate = (data: { subject: string; body: string; application_id?: string; customization?: Customization }): Promise<TemplatePreview> => request('/api/followups/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })

export const getFollowUps = (query = ''): Promise<FollowUpPage> => request('/api/followups' + query)

export const getFollowUpNotices = (): Promise<FollowUpNotice[]> => request('/api/followups/notices')

export const readFollowUpNotice = (id: string): Promise<{ read: boolean }> => request(`/api/followups/notices/${encodeURIComponent(id)}/read`, { method: 'POST' })

export const proposeFollowUp = (appId: string, id: string, latest: boolean): Promise<MessageProposal> => request(`/api/applications/${encodeURIComponent(appId)}/followups/${encodeURIComponent(id)}/proposal?latest=${latest}`)

export const applyFollowUpTemplate = (appId: string, id: string, expected_revision: number, latest: boolean): Promise<FollowUp> => request(`/api/applications/${encodeURIComponent(appId)}/followups/${encodeURIComponent(id)}/apply-template`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ expected_revision, latest }) })

export const getFollowUpAIRequest = (appId: string, id: string, library_document_ids: string[] = []): Promise<Record<string, unknown>> => request(
  `/api/applications/${encodeURIComponent(appId)}/followups/${encodeURIComponent(id)}/ai-request`,
  library_document_ids.length ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ library_document_ids }) } : {},
)

export const generateFollowUpTemplate = (data: { provider: 'chatgpt' | 'claude'; model: string; subject: string; body: string; language: string; tone: string; instructions: string }) => request<{ subject: string; body: string }>('/api/settings/followup-template/generate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }, 120000)

export const generateFollowUp = (appId: string, id: string, provider: 'chatgpt' | 'claude', model: string, expected_revision: number, library_document_ids: string[] = [], refinement_instructions = '') => request<GeneratedFollowUp>(`/api/applications/${encodeURIComponent(appId)}/followups/${encodeURIComponent(id)}/generate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ provider, model, expected_revision, library_document_ids, refinement_instructions }) }, 120000)

export const getFollowUpAIResults = (appId: string, id: string): Promise<FollowUpAIResult[]> => request(`/api/applications/${encodeURIComponent(appId)}/followups/${encodeURIComponent(id)}/ai-results`)

export const importFollowUpAIResult = (appId: string, id: string, result: Record<string, unknown>): Promise<FollowUpAIResult> => request(`/api/applications/${encodeURIComponent(appId)}/followups/${encodeURIComponent(id)}/ai-results`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(result) })
