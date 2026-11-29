/** Work API adapter. */
import type { NoteInput, Note, TaskInput, Task, ApplicationWork, TaskListItem, TimelineEvent, TimelineEntryInput, Timeline, UndoResult } from './types'
import { request } from './client'
import { writeChild } from './client'

export function getWork(id: string): Promise<ApplicationWork> {
  return request(`/api/applications/${encodeURIComponent(id)}/work`)
}

export const createNote = (id: string, data: NoteInput) => writeChild<Note>(id, 'notes', data)

export const updateNote = (id: string, noteId: string, data: NoteInput) => writeChild<Note>(id, 'notes', data, noteId)

export const createTask = (id: string, data: TaskInput) => writeChild<Task>(id, 'tasks', data)

export const updateTask = (id: string, taskId: string, data: { status: Task['status'] }) => writeChild<Task>(id, 'tasks', data, taskId)

export function listTasks(): Promise<TaskListItem[]> {
  return request('/api/tasks')
}

export function getTimeline(id: string): Promise<Timeline> {
  return request(`/api/applications/${encodeURIComponent(id)}/timeline`)
}

export function createTimelineEntry(id: string, data: TimelineEntryInput): Promise<TimelineEvent> {
  return request(`/api/applications/${encodeURIComponent(id)}/timeline`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  })
}

export function updateTimelineEntry(id: string, eventId: string, data: Partial<TimelineEntryInput>): Promise<TimelineEvent> {
  return request(`/api/applications/${encodeURIComponent(id)}/timeline/${encodeURIComponent(eventId)}`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  })
}

export function undoLastChange(id: string): Promise<UndoResult> {
  return request(`/api/applications/${encodeURIComponent(id)}/undo`, { method: 'POST' })
}
