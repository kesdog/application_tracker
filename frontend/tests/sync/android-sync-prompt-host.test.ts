// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import AndroidSyncPromptHost from '../../src/android/AndroidSyncPromptHost.vue'

const sync = vi.hoisted(() => ({ status: vi.fn() }))
vi.mock('../../src/syncClient', () => ({ syncClient: sync }))
const global = { stubs: {
  Dialog: { props: ['visible'], template: '<div v-if="visible"><slot /></div>' },
  AndroidSyncOnboarding: { template: '<div>Sync setup prompt</div>' },
} }
beforeEach(() => { localStorage.clear(); vi.clearAllMocks() })
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear() })

it('opens setup automatically when a connected account has no paired workspace', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ connected: true }), { status: 200 })))
  sync.status.mockResolvedValue({ initialized: false })
  const view = mount(AndroidSyncPromptHost, { global }); await flushPromises()
  expect(view.text()).toContain('Sync setup prompt')
  view.unmount()
})

it('does not reopen setup for an already paired workspace', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ connected: true }), { status: 200 })))
  sync.status.mockResolvedValue({ initialized: true, recovery_required: false })
  const view = mount(AndroidSyncPromptHost, { global }); await flushPromises()
  expect(view.text()).not.toContain('Sync setup prompt')
  view.unmount()
})

it('opens setup after a later Google connection', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ connected: false }), { status: 200 })))
  sync.status.mockResolvedValue({ initialized: false })
  const view = mount(AndroidSyncPromptHost, { global }); await flushPromises()
  expect(view.text()).not.toContain('Sync setup prompt')
  window.dispatchEvent(new Event('tracker:android-google-connected')); await flushPromises()
  expect(view.text()).toContain('Sync setup prompt')
  view.unmount()
})

it('does not repeatedly prompt after the user chose not to set it up', async () => {
  localStorage.setItem('application-tracker:android-sync-prompt:v1', 'true')
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ connected: true }), { status: 200 })))
  const view = mount(AndroidSyncPromptHost, { global }); await flushPromises()
  expect(view.text()).not.toContain('Sync setup prompt')
  expect(sync.status).not.toHaveBeenCalled()
  view.unmount()
})
