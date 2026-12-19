// @vitest-environment jsdom
import '../support/browser'
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import PrimeVue from 'primevue/config'
import { nextTick } from 'vue'
import SyncSettings from '../../src/components/sync/SyncSettings.vue'

const mocks = vi.hoisted(() => ({ status: vi.fn(), run: vi.fn(), setupAccount: vi.fn() }))
vi.mock('../../src/syncClient', () => ({ syncClient: mocks }))

it('shows accessible progress while loading and synchronizing', async () => {
  const status = { initialized: true, label: 'Test', pending_uploads: 0, pending_downloads: 0, conflicts: 0 }
  let finishLoad!: (value: typeof status) => void
  mocks.status.mockReset().mockImplementationOnce(() => new Promise(resolve => { finishLoad = resolve })).mockResolvedValue(status)
  let finishSync!: (value: typeof status) => void
  mocks.run.mockReset().mockImplementation(() => new Promise(resolve => { finishSync = resolve }))
  const wrapper = mount(SyncSettings, { props: { driveReady: true }, global: {
    plugins: [[PrimeVue, { unstyled: true }]], stubs: { PhonePairingLink: true, PhoneCompatibility: true, PersonalSyncSettings: { template: '<div />', methods: { refresh: async () => {} } } },
  } })
  await nextTick()
  expect(wrapper.get('[role="status"]').text()).toContain('Loading sync information')
  finishLoad(status); await flushPromises()
  await wrapper.findAll('button').find(button => button.text() === 'Sync now')!.trigger('click')
  expect(wrapper.get('[role="status"]').text()).toContain('Synchronizing')
  finishSync(status); await flushPromises()
  expect(wrapper.text()).not.toContain('Synchronizing…')
  expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  wrapper.unmount()
})

it('loads the workspace started on a phone without creating a separate workspace or requiring a QR', async () => {
  const status = { initialized: false, pending_uploads: 0, pending_downloads: 0, conflicts: 0 }
  mocks.status.mockReset().mockResolvedValueOnce(status).mockResolvedValue({ ...status, initialized: true, label: 'Desktop' })
  mocks.setupAccount.mockReset().mockResolvedValue({ ready: true, returning: true })
  const wrapper = mount(SyncSettings, { props: { driveReady: true }, global: {
    plugins: [[PrimeVue, { unstyled: true }]], stubs: { PhonePairingLink: true, PhoneCompatibility: true, PersonalSyncSettings: { template: '<div />', methods: { refresh: async () => {} } } },
  } })
  await flushPromises()
  expect(wrapper.text()).toContain('including files added on your phone')
  await wrapper.findAll('button').find(button => button.text() === 'Connect and sync this workspace')!.trigger('click')
  await flushPromises()
  expect(mocks.setupAccount).toHaveBeenCalledWith('Desktop')
  expect(wrapper.text()).toContain('Sync now')
  expect(wrapper.text()).not.toContain('Connect and sync this workspace')
  expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  wrapper.unmount()
})
