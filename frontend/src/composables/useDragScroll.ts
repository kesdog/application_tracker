import { onBeforeUnmount, ref, watch, type Ref } from 'vue'

/** Mouse dragging supplements native touch/trackpad scrolling, without stealing taps. */
export function useDragScroll(viewport: Ref<HTMLElement | null>) {
  const overflowing = ref(false)
  let dispose = () => {}
  watch(viewport, element => {
    dispose()
    overflowing.value = false
    if (!element) return
    let start: { id: number; x: number; y: number; left: number } | null = null
    let dragging = false
    let suppressClick = false
    let clickTimer: ReturnType<typeof setTimeout> | undefined
    const measure = () => { overflowing.value = element.scrollWidth > element.clientWidth + 1 }
    const down = (event: PointerEvent) => {
      if (event.pointerType === 'touch' || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || !overflowing.value) return
      if ((event.target as Element).closest('button, input, select, textarea, [role="button"], [contenteditable="true"]')) return
      const bounds = element.getBoundingClientRect()
      if (event.clientY >= bounds.top + element.clientHeight || event.clientX >= bounds.left + element.clientWidth) return
      start = { id: event.pointerId, x: event.clientX, y: event.clientY, left: element.scrollLeft }
    }
    const move = (event: PointerEvent) => {
      if (!start || event.pointerId !== start.id) return
      const dx = event.clientX - start.x
      if (!dragging) {
        if (Math.abs(dx) < 8) return
        if (Math.abs(event.clientY - start.y) > Math.abs(dx)) { start = null; return }
        dragging = true
        element.classList.add('is-dragging')
        element.setPointerCapture?.(event.pointerId)
        window.getSelection()?.removeAllRanges()
      }
      event.preventDefault()
      element.scrollLeft = start.left - dx
    }
    const finish = (event: PointerEvent) => {
      if (!start || event.pointerId !== start.id) return
      const id = start.id
      start = null
      suppressClick = dragging && event.type === 'pointerup'
      dragging = false
      element.classList.remove('is-dragging')
      if (element.hasPointerCapture?.(id)) element.releasePointerCapture(id)
      clearTimeout(clickTimer)
      clickTimer = setTimeout(() => { suppressClick = false }, 0)
    }
    const leave = () => { if (!dragging) start = null }
    const click = (event: MouseEvent) => {
      if (!suppressClick || event.detail === 0) return
      event.preventDefault()
      event.stopImmediatePropagation()
    }
    const drag = (event: DragEvent) => { if (start) event.preventDefault() }
    const key = (event: KeyboardEvent) => {
      if (event.target !== element || event.ctrlKey || event.metaKey || event.altKey || !overflowing.value) return
      const step = Math.max(80, element.clientWidth * .75)
      const positions: Record<string, number> = { ArrowLeft: element.scrollLeft - step, ArrowRight: element.scrollLeft + step, Home: 0, End: element.scrollWidth }
      if (!(event.key in positions)) return
      event.preventDefault()
      element.scrollLeft = positions[event.key]!
    }
    element.addEventListener('pointerdown', down)
    element.addEventListener('pointermove', move)
    element.addEventListener('pointerup', finish)
    element.addEventListener('pointercancel', finish)
    element.addEventListener('lostpointercapture', finish)
    element.addEventListener('pointerleave', leave)
    element.addEventListener('click', click, true)
    element.addEventListener('dragstart', drag)
    element.addEventListener('keydown', key)
    const resize = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure)
    const observeSize = () => {
      resize?.disconnect()
      resize?.observe(element)
      for (const child of element.children) resize?.observe(child)
      measure()
    }
    const mutation = new MutationObserver(observeSize)
    mutation.observe(element, { childList: true, subtree: true })
    window.addEventListener('resize', measure)
    observeSize()
    dispose = () => {
      if (start && element.hasPointerCapture?.(start.id)) element.releasePointerCapture(start.id)
      start = null
      clearTimeout(clickTimer)
      resize?.disconnect()
      mutation.disconnect()
      window.removeEventListener('resize', measure)
      element.removeEventListener('pointerdown', down)
      element.removeEventListener('pointermove', move)
      element.removeEventListener('pointerup', finish)
      element.removeEventListener('pointercancel', finish)
      element.removeEventListener('lostpointercapture', finish)
      element.removeEventListener('pointerleave', leave)
      element.removeEventListener('click', click, true)
      element.removeEventListener('dragstart', drag)
      element.removeEventListener('keydown', key)
      element.classList.remove('is-dragging')
    }
  }, { flush: 'post' })
  onBeforeUnmount(() => dispose())
  return { overflowing }
}
