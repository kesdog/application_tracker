// @vitest-environment jsdom
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import UpdateNotice from '../../src/updates/UpdateNotice.vue'

enableAutoUnmount(afterEach)
afterEach(() => { vi.unstubAllGlobals(); delete (window as any).trackerPhoneUpdates })

it('offers a desktop update without installing until an explicit click, then passes the version', async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ version: '2.0.0', busy: false, error: '' }), { headers: { 'Content-Type': 'application/json' } }))
  vi.stubGlobal('fetch', fetcher)
  const wrapper = mount(UpdateNotice, { props: { client: 'desktop' } })
  await flushPromises()
  expect(fetcher).toHaveBeenCalledTimes(1)
  expect(fetcher.mock.calls[0]![0]).toBe('/api/desktop-update')
  await wrapper.findAll('button').find(button => button.text() === 'Update')!.trigger('click')
  await flushPromises()
  expect(JSON.parse(fetcher.mock.calls[1]![1].body)).toEqual({ action: 'install', version: '2.0.0' })
})

it('phone update actions use only the native phone port and never the desktop endpoint', async () => {
  const fetcher = vi.fn(), port = { postMessage: vi.fn(), onmessage: null as any }
  vi.stubGlobal('fetch', fetcher); (window as any).trackerPhoneUpdates = port
  const wrapper = mount(UpdateNotice, { props: { client: 'android' } })
  expect(JSON.parse(port.postMessage.mock.calls[0]![0])).toEqual({ action: 'status' })
  port.onmessage({ data: JSON.stringify({ version: '2.0.0', busy: false, error: '' }) })
  await flushPromises()
  await wrapper.findAll('button').find(button => button.text() === 'Skip this version')!.trigger('click')
  expect(JSON.parse(port.postMessage.mock.calls[1]![0])).toEqual({ action: 'skip', version: '2.0.0' })
  expect(fetcher).not.toHaveBeenCalled()
})

it('a web phone without a native updater does not consume desktop releases', async () => {
  const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher)
  const wrapper = mount(UpdateNotice, { props: { client: 'android' } })
  await flushPromises()
  expect(wrapper.find('aside').exists()).toBe(false)
  expect(fetcher).not.toHaveBeenCalled()
})
