// @vitest-environment jsdom
import '../support/browser'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import PrimeVue from 'primevue/config'
import Documents from '../../src/Documents.vue'
import * as api from '../../src/api'
import { syncClient } from '../../src/syncClient'

vi.mock('../../src/api', async original => ({ ...await original<typeof import('../../src/api')>(),
  listLibraryDocuments: vi.fn(), getGeneralResume: vi.fn(),
}))
vi.mock('../../src/syncClient', () => ({ syncClient: { status: vi.fn(), run: vi.fn() } }))
enableAutoUnmount(afterEach)
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
const saved: api.LibraryDocument = { id: 'one', type: 'CV', filename: 'Saved CV.txt', size_bytes: 123,
  status: 'available', truncated: false, created_at: '2026-12-18T10:00:00' }
const status = { initialized: true, pending_uploads: 0, pending_downloads: 0, conflicts: 0 }
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(api.listLibraryDocuments).mockResolvedValue([saved])
  vi.mocked(api.getGeneralResume).mockResolvedValue(null)
  vi.mocked(syncClient.status).mockResolvedValue(status)
  vi.mocked(syncClient.run).mockResolvedValue(status)
})

it('shows local files first and refreshes the library and General CV after on-demand sync', async () => {
  const view = mount(Documents, { global }); await flushPromises()
  expect(view.text()).toContain('Saved CV.txt')
  expect(syncClient.run).not.toHaveBeenCalled()
  vi.mocked(api.listLibraryDocuments).mockResolvedValue([saved, { ...saved, id: 'two', filename: 'New CV.txt' }])
  vi.mocked(api.getGeneralResume).mockResolvedValue({ filename: 'Updated general.txt', status: 'available', truncated: false })
  await view.findAll('button').find(button => button.text() === 'Refresh documents')!.trigger('click')
  await flushPromises()
  expect(syncClient.run).toHaveBeenCalledTimes(1)
  expect(view.text()).toContain('New CV.txt')
  expect(view.text()).toContain('Updated general.txt')
})

it('refreshes after background imports without losing an open upload form', async () => {
  const view = mount(Documents, { global }); await flushPromises()
  await view.findAll('button').find(button => button.text() === 'Add a file')!.trigger('click')
  const file = new File(['Local unsaved CV'], 'unsaved.txt')
  Object.defineProperty(view.get('#library-upload input[type=file]').element, 'files', { value: [file] })
  await view.get('#library-upload input[type=file]').trigger('change')
  vi.mocked(api.listLibraryDocuments).mockResolvedValue([saved, { ...saved, id: 'two', filename: 'Imported CV.txt' }])
  window.dispatchEvent(new CustomEvent('tracker:invalidate', { detail: { topic: 'documents.updated', application_id: null } }))
  await flushPromises()
  expect(view.text()).toContain('Imported CV.txt')
  expect(view.get('#library-upload').isVisible()).toBe(true)
  expect(view.get<HTMLInputElement>('#library-upload input[type=file]').element.files?.[0]).toBe(file)
  expect(syncClient.run).not.toHaveBeenCalled()
})

it('keeps saved files visible with an error when cloud refresh fails', async () => {
  const view = mount(Documents, { global }); await flushPromises()
  vi.mocked(syncClient.run).mockResolvedValue({ ...status, error: 'Offline. Local changes remain saved.' })
  await view.findAll('button').find(button => button.text() === 'Refresh documents')!.trigger('click')
  await flushPromises()
  expect(view.text()).toContain('Saved CV.txt')
  expect(view.get('[role=alert]').text()).toContain('Offline')
})
