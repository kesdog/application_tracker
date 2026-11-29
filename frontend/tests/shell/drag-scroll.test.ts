// @vitest-environment jsdom
import '../support/browser'
import { afterEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import ScrollRegion from '../../src/components/shared/ScrollRegion.vue'

enableAutoUnmount(afterEach)
afterEach(() => vi.restoreAllMocks())

async function setup(width = 600) {
  const wrapper = mount(ScrollRegion, { props: { label: 'Applications' }, slots: { default: '<table><tbody><tr><td><a href="#record">Open record</a><input aria-label="Select record" type="checkbox" /></td></tr></tbody></table>' } })
  const viewport = wrapper.get('.at-scroll-viewport').element as HTMLElement
  Object.defineProperties(viewport, { clientWidth: { value: 200 }, clientHeight: { value: 100 }, scrollWidth: { value: width } })
  vi.spyOn(viewport, 'getBoundingClientRect').mockReturnValue({ top: 0, left: 0 } as DOMRect)
  viewport.setPointerCapture = vi.fn()
  viewport.hasPointerCapture = vi.fn(() => true)
  viewport.releasePointerCapture = vi.fn()
  window.dispatchEvent(new Event('resize'))
  await flushPromises()
  function pointer(type: string, x: number, y = 30, target: Element = viewport, pointerType = 'mouse') {
    const event = new Event(type, { bubbles: true, cancelable: true })
    Object.assign(event, { pointerId: 1, pointerType, button: 0, clientX: x, clientY: y })
    target.dispatchEvent(event)
    return event
  }
  return { wrapper, viewport, pointer }
}

it('scrolls by dragging and suppresses the resulting link/row click, while a normal click still works', async () => {
  const { wrapper, viewport, pointer } = await setup()
  const link = wrapper.get('a').element
  const clicked = vi.fn()
  link.addEventListener('click', clicked)
  pointer('pointerdown', 160, 30, link)
  pointer('pointermove', 40)
  expect(viewport.scrollLeft).toBe(120)
  pointer('pointerup', 40)
  const draggedClick = new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 })
  link.dispatchEvent(draggedClick)
  expect(draggedClick.defaultPrevented).toBe(true)
  expect(clicked).not.toHaveBeenCalled()
  await new Promise(resolve => setTimeout(resolve, 0))
  pointer('pointerdown', 100, 30, link)
  pointer('pointerup', 100)
  link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 }))
  expect(clicked).toHaveBeenCalledOnce()
})

it('preserves native touch gestures, selection controls, small movements and vertical movement', async () => {
  const { wrapper, viewport, pointer } = await setup()
  expect(pointer('pointerdown', 160, 30, viewport, 'touch').defaultPrevented).toBe(false)
  expect(pointer('pointermove', 40, 30, viewport, 'touch').defaultPrevented).toBe(false)
  expect(viewport.scrollLeft).toBe(0)
  pointer('pointerdown', 160, 30, wrapper.get('input').element)
  pointer('pointermove', 40)
  expect(viewport.scrollLeft).toBe(0)
  pointer('pointerdown', 160)
  pointer('pointermove', 156)
  pointer('pointerup', 156)
  expect(viewport.scrollLeft).toBe(0)
  pointer('pointerdown', 160)
  pointer('pointermove', 140, 80)
  expect(viewport.scrollLeft).toBe(0)
  expect(viewport.classList.contains('is-dragging')).toBe(false)
})

it('provides named keyboard scrolling without intercepting controls or rows, and keeps its label current', async () => {
  const { wrapper, viewport } = await setup()
  expect(viewport.getAttribute('aria-label')).toBe('Applications')
  expect(wrapper.get('.scroll-hint').classes()).not.toContain('sr-only')
  await wrapper.get('.at-scroll-viewport').trigger('keydown', { key: 'ArrowRight' })
  expect(viewport.scrollLeft).toBe(150)
  await wrapper.get('input').trigger('keydown', { key: 'ArrowRight' })
  expect(viewport.scrollLeft).toBe(150)
  await wrapper.setProps({ label: 'Candidatures' })
  expect(viewport.getAttribute('aria-label')).toBe('Candidatures')
})

it('does not start a drag or show a scroll hint when the table fits', async () => {
  const { wrapper, viewport, pointer } = await setup(200)
  expect(wrapper.get('.scroll-hint').classes()).toContain('sr-only')
  pointer('pointerdown', 160)
  pointer('pointermove', 40)
  expect(viewport.scrollLeft).toBe(0)
})

it('releases pointer capture and listeners when unmounted during a drag', async () => {
  const { wrapper, viewport, pointer } = await setup()
  pointer('pointerdown', 160)
  pointer('pointermove', 100)
  wrapper.unmount()
  pointer('pointermove', 40)
  expect(viewport.scrollLeft).toBe(60)
  expect(viewport.releasePointerCapture).toHaveBeenCalledWith(1)
  expect(viewport.classList.contains('is-dragging')).toBe(false)
})
