// @vitest-environment jsdom
import '../support/browser'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import PrimeVue from 'primevue/config'
import PersonalSyncSettings from '../../src/components/sync/PersonalSyncSettings.vue'
import { syncClient } from '../../src/syncClient'

vi.mock('../../src/syncClient', () => ({ syncClient: {
  personalStatus: vi.fn(), personalConflicts: vi.fn(), configurePersonal: vi.fn(), run: vi.fn(), resolvePersonal: vi.fn(),
} }))
const status = { enabled: true, running: false, pending_uploads: 0, conflicts: 0, waiting_for_applications: 0, last_success: null, error: null }
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
enableAutoUnmount(afterEach)
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(syncClient.personalStatus).mockResolvedValue({ ...status })
  vi.mocked(syncClient.personalConflicts).mockResolvedValue([])
})

it('shows automatic sync without a per-device enable switch or duplicate sync action', async () => {
  const wrapper = mount(PersonalSyncSettings, { props: { driveReady: true }, global }); await flushPromises()
  expect(syncClient.run).not.toHaveBeenCalled()
  expect(wrapper.text()).toContain('sync automatically across devices')
  expect(wrapper.find('input[type=checkbox]').exists()).toBe(false)
  expect(wrapper.findAll('button').some(button => button.text() === 'Sync now')).toBe(false)
  await wrapper.findAll('button').find(button => button.text() === 'Refresh CV/contact status')!.trigger('click'); await flushPromises()
  expect(syncClient.configurePersonal).not.toHaveBeenCalled()
  expect(syncClient.personalStatus).toHaveBeenCalledTimes(2)
  expect(syncClient.run).not.toHaveBeenCalled()
})

it('requires a reviewed CV version and keeps the choice after a rejected stale resolution', async () => {
  const conflict = { key: 'general_resume:cv', heads: ['left', 'right'], reason: 'competing_values', versions: [
    { head: 'left', filename: 'Desktop CV.pdf', contact_name: null, deleted: false, preview: 'Desktop experience' },
    { head: 'right', filename: 'Phone CV.pdf', contact_name: null, deleted: false, preview: 'Phone experience' },
  ] }
  vi.mocked(syncClient.personalStatus).mockResolvedValue({ ...status, enabled: true, conflicts: 1 })
  vi.mocked(syncClient.personalConflicts).mockResolvedValue([conflict])
  vi.mocked(syncClient.resolvePersonal).mockRejectedValue(new Error('Conflict changed. Refresh.'))
  const wrapper = mount(PersonalSyncSettings, { props: { driveReady: true }, global }); await flushPromises()
  const save = () => wrapper.findAll('button').find(button => button.text() === 'Save reviewed version')!
  expect(save().attributes('disabled')).toBeDefined()
  await wrapper.get('select').setValue('right')
  expect(wrapper.get('pre').text()).toBe('Phone experience')
  await save().trigger('click'); await flushPromises()
  expect(syncClient.resolvePersonal).toHaveBeenCalledWith(conflict, 'right')
  expect(wrapper.text()).toContain('Conflict changed')
  expect((wrapper.get('select').element as HTMLSelectElement).value).toBe('right')
  vi.mocked(syncClient.personalConflicts).mockResolvedValue([{ ...conflict, heads: ['left', 'right', 'new'] }])
  await wrapper.findAll('button').find(button => button.text() === 'Refresh CV/contact status')!.trigger('click'); await flushPromises()
  expect(save().attributes('disabled')).toBeDefined()
})
