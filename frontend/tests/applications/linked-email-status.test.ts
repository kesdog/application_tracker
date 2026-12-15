// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import LinkedEmailStatus from '../../src/components/applications/LinkedEmailStatus.vue'
import { request } from '../../src/api/client'

vi.mock('../../src/api/client', () => ({ request: vi.fn() }))
enableAutoUnmount(afterEach)
const props = { applicationId: 'app-1', reference: 'https://mail.google.com/mail/u/0/#all/abcdef123456' }
const scan = (state: string) => [{ id: 'scan-1', state, reference: props.reference, message: null, result: null }]
function render() {
  return mount(LinkedEmailStatus, { props, global: { stubs: { Button: { template: '<button><slot /></button>' }, EmailReference: true } } })
}
beforeEach(() => { vi.useFakeTimers(); vi.mocked(request).mockReset() })
afterEach(() => { vi.useRealTimers() })

it('shows queued work and refreshes its parent once when processing finishes', async () => {
  vi.mocked(request).mockResolvedValueOnce(scan('PENDING')).mockResolvedValueOnce(scan('DONE'))
  const wrapper = render()
  await flushPromises()
  expect(wrapper.text()).toContain('Email scan queued')
  await vi.advanceTimersByTimeAsync(2000)
  await flushPromises()
  expect(wrapper.text()).toContain('Email processed')
  expect(wrapper.emitted('changed')).toHaveLength(1)
  await vi.advanceTimersByTimeAsync(4000)
  expect(request).toHaveBeenCalledTimes(2)
})

it('resubmits existing references and shows a missing connection without claiming completion', async () => {
  vi.mocked(request).mockResolvedValueOnce([]).mockResolvedValueOnce(scan('WAITING_CONNECTION'))
  const wrapper = render()
  await flushPromises()
  await wrapper.get('button').trigger('click')
  await flushPromises()
  expect(request).toHaveBeenLastCalledWith('/api/applications/app-1/linked-emails/scan', { method: 'POST' })
  expect(wrapper.text()).toContain('Gmail connection needed')
  expect(wrapper.emitted('changed')).toBeUndefined()
})

it('does not emit updates after unmounting an in-flight scan', async () => {
  let finish!: (value: unknown) => void
  vi.mocked(request).mockResolvedValueOnce(scan('PENDING')).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  const wrapper = render()
  await flushPromises()
  await vi.advanceTimersByTimeAsync(2000)
  wrapper.unmount()
  finish(scan('DONE'))
  await flushPromises()
  expect(wrapper.emitted('changed')).toBeUndefined()
})
