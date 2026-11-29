/** Portable foreground activity tracking. No framework, provider or API imports. */
export function trackActivity(report: () => Promise<unknown>, options: {
  target?: Window; page?: Document; clock?: () => number; interval?: number
} = {}): () => void {
  const target = options.target ?? window
  const page = options.page ?? document
  const clock = options.clock ?? Date.now
  const interval = options.interval ?? 60_000
  let last = -Infinity
  let pending = false
  let stopped = false
  function activity() {
    if (stopped || page.visibilityState !== 'visible' || pending || clock() - last < interval) return
    pending = true
    const started = clock()
    void report().then(() => { last = started }).catch(() => {
      // A failed report does not consume activity; retry on the next interaction.
    }).finally(() => { pending = false })
  }
  const events = ['pointerdown', 'keydown', 'scroll', 'focus'] as const
  for (const event of events) target.addEventListener(event, activity, { passive: true })
  page.addEventListener('visibilitychange', activity)
  activity()
  return () => {
    stopped = true
    for (const event of events) target.removeEventListener(event, activity)
    page.removeEventListener('visibilitychange', activity)
  }
}
