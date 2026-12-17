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
const status = { enabled: false, running: false, pending_uploads: 0, conflicts: 0, waiting_for_applications: 0, last_success: null, error: null }
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
enableAutoUnmount(afterEach)
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(syncClient.personalStatus).mockResolvedValue({ ...status })
  vi.mocked(syncClient.personalConflicts).mockResolvedValue([])
})

it('keeps CV and contact transfer off until the user enables it, then synchronizes', async () => {
  const wrapper = mount(PersonalSyncSettings, { props: { driveReady: true }, global }); await flushPromises()
  expect(syncClient.run).not.toHaveBeenCalled()
  expect(wrapper.text()).toContain('Filenames and contents are encrypted')
  await wrapper.get('input[type=checkbox]').setValue(true)
  vi.mocked(syncClient.configurePersonal).mockResolvedValue({ ...status, enabled: true })
  vi.mocked(syncClient.personalStatus).mockResolvedValue({ ...status, enabled: true })
  vi.mocked(syncClient.run).mockResolvedValue({ initialized: true, pending_uploads: 0, pending_downloads: 0, conflicts: 0 })
  await wrapper.get('form').trigger('submit'); await flushPromises()
  expect(syncClient.configurePersonal).toHaveBeenCalledWith(true)
  expect(syncClient.run).toHaveBeenCalledTimes(1)
  expect(wrapper.emitted('synced')).toHaveLength(1)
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
