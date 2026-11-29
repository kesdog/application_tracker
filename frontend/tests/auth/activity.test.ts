// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { trackActivity } from '../../src/session/activity'

afterEach(() => vi.restoreAllMocks())

it('reports foreground interactions, throttles, and removes all listeners on stop', async () => {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  let now = 0
  const report = vi.fn().mockResolvedValue(undefined)
  const stop = trackActivity(report, { clock: () => now })
  await vi.waitFor(() => expect(report).toHaveBeenCalledTimes(1))
  await new Promise(resolve => setTimeout(resolve, 0))
  window.dispatchEvent(new Event('pointerdown'))
  expect(report).toHaveBeenCalledTimes(1)
  now = 60_000
  window.dispatchEvent(new Event('keydown'))
  await vi.waitFor(() => expect(report).toHaveBeenCalledTimes(2))
  stop()
  now += 60_000
  window.dispatchEvent(new Event('focus'))
  document.dispatchEvent(new Event('visibilitychange'))
  expect(report).toHaveBeenCalledTimes(2)
})

it('does not renew from a background tab, and retries failed reports on interaction', async () => {
  const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
  const report = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue(undefined)
  const stop = trackActivity(report)
  expect(report).not.toHaveBeenCalled()
  visibility.mockReturnValue('visible')
  document.dispatchEvent(new Event('visibilitychange'))
  await new Promise(resolve => setTimeout(resolve, 0))
  window.dispatchEvent(new Event('pointerdown'))
  await vi.waitFor(() => expect(report).toHaveBeenCalledTimes(2))
  stop()
})
