// @vitest-environment jsdom
import '../support/browser'
import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import AndroidGoogleSettings from '../../src/android/AndroidGoogleSettings.vue'

afterEach(() => vi.unstubAllGlobals())

it('connects Google on request and enables the sync panel', async () => {
  const fetcher = vi.fn(async (_url: string, options: RequestInit) => new Response(JSON.stringify(
    options.method === 'POST' ? { connected: true, email: 'user@example.test' } : { connected: false, email: null },
  ), { status: 200, headers: { 'Content-Type': 'application/json' } }))
  vi.stubGlobal('fetch', fetcher)
  const wrapper = mount(AndroidGoogleSettings, { global: {
    plugins: [[PrimeVue, { unstyled: true }]],
    stubs: { SyncSettings: { props: ['driveReady'], template: '<div data-test="sync">{{ driveReady }}</div>' } },
  } })
  await flushPromises()
  expect(wrapper.get('[data-test="sync"]').text()).toBe('false')
  await wrapper.findAll('button').find(button => button.text() === 'Connect Google Drive')!.trigger('click')
  await flushPromises()
  expect(fetcher).toHaveBeenCalledWith('/api/android/google/connect', { method: 'POST' })
  expect(fetcher).toHaveBeenLastCalledWith('/api/android/google/setup-sync', { method: 'POST' })
  expect(wrapper.get('[data-test="sync"]').text()).toBe('true')
  expect(wrapper.text()).toContain('user@example.test')
  wrapper.unmount()
})
