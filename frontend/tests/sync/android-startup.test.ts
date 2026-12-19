// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import AndroidStartup from '../../src/android/AndroidStartup.vue'
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())
function reply(value: unknown) { return new Response(JSON.stringify(value), { status: 200 }) }
it('starts with Google and loads returning data without password or workspace creation', async () => {
  const fetcher = vi.fn().mockResolvedValueOnce(reply({ connected: false }))
    .mockResolvedValueOnce(reply({ connected: true })).mockResolvedValueOnce(reply({ ready: true, returning: true }))
  vi.stubGlobal('fetch', fetcher)
  const view = mount(AndroidStartup, { global }); await flushPromises()
  expect(view.find('input').exists()).toBe(false)
  expect(view.text()).not.toContain('Create workspace')
  await view.findAll('button').find(button => button.text() === 'Continue with Google')!.trigger('click'); await flushPromises()
  expect(fetcher).toHaveBeenLastCalledWith('/api/android/google/setup-sync', { method: 'POST' })
  expect(view.emitted('ready')).toHaveLength(1)
  expect(localStorage.getItem('application-tracker:welcome:v1')).toBe('true')
  view.unmount()
})
it('keeps normal onboarding for a new Google account', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(reply({ connected: true })).mockResolvedValueOnce(reply({ ready: true, returning: false })))
  const view = mount(AndroidStartup, { global }); await flushPromises()
  expect(view.emitted('ready')).toHaveLength(1)
  expect(localStorage.getItem('application-tracker:welcome:v1')).toBeNull()
  view.unmount()
})
it('allows a previously used app to open offline', async () => {
  localStorage.setItem('application-tracker:android-started:v1', 'true')
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('Offline')))
  const view = mount(AndroidStartup, { global }); await flushPromises()
  expect(view.emitted('ready')).toHaveLength(1)
  view.unmount()
})

it('keeps sync failures visible and retries without another Google sign-in', async () => {
  const fetcher = vi.fn().mockResolvedValueOnce(reply({ connected: true }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Reconnect Google', step: 'account_recovery', code: 'authorization' }), { status: 409 }))
    .mockResolvedValueOnce(reply({ ready: true, returning: true }))
  vi.stubGlobal('fetch', fetcher)
  const view = mount(AndroidStartup, { global }); await flushPromises()
  expect(view.emitted('ready')).toBeUndefined()
  expect(view.text()).toContain('account_recovery / authorization')
  expect(view.text()).toContain('Sync details')
  await view.findAll('button').find(button => button.text() === 'Try sync again')!.trigger('click'); await flushPromises()
  expect(fetcher).toHaveBeenLastCalledWith('/api/android/google/setup-sync', { method: 'POST' })
  expect(view.emitted('ready')).toHaveLength(1)
  view.unmount()
})

it('opens saved records immediately without waiting for Google or repeating setup', async () => {
  localStorage.setItem('application-tracker:android-started:v1', 'true')
  const fetcher = vi.fn(() => new Promise<Response>(() => {}))
  vi.stubGlobal('fetch', fetcher)
  const view = mount(AndroidStartup, { global }); await flushPromises()
  expect(view.emitted('ready')).toHaveLength(1)
  expect(fetcher).not.toHaveBeenCalled()
  view.unmount()
})
