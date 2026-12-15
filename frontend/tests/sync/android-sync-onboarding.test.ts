// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import AndroidSyncOnboarding from '../../src/android/AndroidSyncOnboarding.vue'

const sync = vi.hoisted(() => ({ status: vi.fn(), initialize: vi.fn(), run: vi.fn() }))
vi.mock('../../src/syncClient', () => ({ syncClient: sync }))
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
beforeEach(() => { localStorage.clear(); vi.clearAllMocks(); sync.status.mockResolvedValue({ initialized: false }) })
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear() })
const response = (hasData: boolean) => new Response(JSON.stringify({ has_data: hasData }), { status: 200 })

it('asks before importing an existing encrypted workspace and syncs after pairing', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(true)))
  sync.initialize.mockResolvedValue({ recovery_export: 'private-test-export' })
  sync.run.mockResolvedValue({ error: null })
  const view = mount(AndroidSyncOnboarding, { global }); await flushPromises()
  expect(view.text()).toContain('Existing encrypted tracker data')
  expect(sync.initialize).not.toHaveBeenCalled()
  await view.get('#android-recovery').setValue('private-test-export')
  await view.findAll('button').find(button => button.text() === 'Import and sync')!.trigger('click'); await flushPromises()
  expect(sync.initialize).toHaveBeenCalledWith('Android', 'private-test-export')
  expect(sync.run).toHaveBeenCalledOnce()
  expect(view.emitted('settled')).toHaveLength(1)
  expect(localStorage.getItem('application-tracker:android-sync-prompt:v1')).toBe('true')
  expect(JSON.stringify(localStorage)).not.toContain('private-test-export')
  view.unmount()
})

it('does not create a workspace when discovery fails', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 503 })))
  const view = mount(AndroidSyncOnboarding, { global }); await flushPromises()
  expect(view.get('[role="alert"]').text()).toContain('Could not check Google Drive')
  expect(sync.initialize).not.toHaveBeenCalled()
  expect(view.text()).not.toContain('Start automatic sync')
  view.unmount()
})

it('offers a new workspace only when no cloud data was found and displays its recovery key', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(false)))
  sync.initialize.mockResolvedValue({ recovery_export: 'private-new-export' }); sync.run.mockResolvedValue({ error: null })
  const view = mount(AndroidSyncOnboarding, { global }); await flushPromises()
  await view.findAll('button').find(button => button.text() === 'Start automatic sync')!.trigger('click'); await flushPromises()
  expect(sync.initialize).toHaveBeenCalledWith('Android', null)
  expect((view.get('textarea').element as HTMLTextAreaElement).value).toBe('private-new-export')
  expect(view.emitted('settled')).toBeUndefined()
  view.unmount()
})

it('skips the prompt and discovery for an already paired workspace', async () => {
  sync.status.mockResolvedValue({ initialized: true, recovery_required: false })
  const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher)
  const view = mount(AndroidSyncOnboarding, { global }); await flushPromises()
  expect(view.emitted('settled')).toHaveLength(1)
  expect(fetcher).not.toHaveBeenCalled()
  view.unmount()
})
