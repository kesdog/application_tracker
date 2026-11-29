/** Interviews API adapter. */
import type { InterviewInput, Interview, InterviewListItem, InterviewContext } from './types'
import { request } from './client'
import { writeChild } from './client'

export function listApplicationInterviews(applicationId: string): Promise<Interview[]> {
  return request(`/api/applications/${encodeURIComponent(applicationId)}/interviews`)
}

export function createInterview(applicationId: string, data: InterviewInput): Promise<Interview> {
  return writeChild<Interview>(applicationId, 'interviews', data)
}

export function updateInterview(applicationId: string, interviewId: string, data: Partial<InterviewInput>): Promise<Interview> {
  return writeChild<Interview>(applicationId, 'interviews', data, interviewId)
}

export function deleteInterview(applicationId: string, interviewId: string): Promise<void> {
  return request(`/api/applications/${encodeURIComponent(applicationId)}/interviews/${encodeURIComponent(interviewId)}`, { method: 'DELETE' })
}

export function listInterviews(): Promise<InterviewListItem[]> {
  return request('/api/interviews')
}

export function getInterviewContext(interviewId: string): Promise<InterviewContext> {
  return request(`/api/interviews/${encodeURIComponent(interviewId)}/context`)
}
