/** Poll bounded local events because the Android bridge cannot stream SSE. */
export function observeAndroidInvalidations(target: Window = window): () => void {
  let cursor: number | null = null, timer = 0, stopped = false, running = false
  const controller = new AbortController()
  const schedule = () => { if (!stopped) timer = target.setTimeout(poll, 3000) }
  async function poll() {
    if (stopped || running) return
    if (target.document.hidden) { schedule(); return }
    running = true
    try {
      const response = await target.fetch('/api/android/events' + (cursor === null ? '' : `?after=${cursor}`), { signal: controller.signal, cache: 'no-store' })
      if (!response.ok) return
      const data = await response.json()
      if (!Number.isSafeInteger(data.cursor) || data.cursor < 0 || (cursor !== null && data.cursor < cursor) || !Array.isArray(data.events) || data.events.length > 100) return
      cursor = data.cursor
      if (stopped) return
      for (const event of data.events) {
        if (typeof event?.topic !== 'string' || (event.application_id !== null && typeof event.application_id !== 'string')) continue
        target.dispatchEvent(new CustomEvent('tracker:invalidate', { detail: { topic: event.topic, application_id: event.application_id } }))
      }
    } catch { /* Retry reads after connectivity or lifecycle changes. */ }
    finally { running = false; schedule() }
  }
  function wake() { if (!target.document.hidden) { target.clearTimeout(timer); void poll() } }
  target.document.addEventListener('visibilitychange', wake)
  void poll()
  return () => { stopped = true; target.clearTimeout(timer); controller.abort(); target.document.removeEventListener('visibilitychange', wake) }
}
