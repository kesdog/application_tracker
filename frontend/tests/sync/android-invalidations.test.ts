// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { observeAndroidInvalidations } from '../../src/android/invalidations'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

it('replays new local invalidations while the Android interface is visible', async () => {
  vi.useFakeTimers()
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
  const fetcher = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ cursor: 4, events: [] }), { status: 200 }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ cursor: 5, events: [{ topic: 'application.updated', application_id: 'sample' }] }), { status: 200 }))
  vi.stubGlobal('fetch', fetcher)
  const events: unknown[] = []
  const listener = (event: Event) => events.push((event as CustomEvent).detail)
  window.addEventListener('tracker:invalidate', listener)
  const stop = observeAndroidInvalidations()
  await vi.advanceTimersByTimeAsync(0)
  await vi.advanceTimersByTimeAsync(3000)
  expect(fetcher.mock.calls[1]?.[0]).toBe('/api/android/events?after=4')
  expect(events).toEqual([{ topic: 'application.updated', application_id: 'sample' }])
  stop(); window.removeEventListener('tracker:invalidate', listener)
  await vi.advanceTimersByTimeAsync(6000)
  expect(fetcher).toHaveBeenCalledTimes(2)
})
