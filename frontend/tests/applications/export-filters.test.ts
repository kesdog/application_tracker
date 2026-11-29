// @vitest-environment jsdom
import '../support/browser'
import { afterEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import Exports from '../../src/Exports.vue'
import { appliedFilters, blankFilters } from '../../src/applicationFilters'

enableAutoUnmount(afterEach)
afterEach(() => { Object.assign(appliedFilters, blankFilters()); vi.unstubAllGlobals() })

it('carries application filters into the filtered export and clears them without changing the all-records export', async () => {
  vi.stubGlobal('matchMedia', vi.fn().mockImplementation(query => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} })))
  Object.assign(appliedFilters, blankFilters(), {
    company: 'Atelier & École', status: 'INTERVIEW', contract_type: 'CDI',
    date_from: '2026-11-01', date_to: '2026-11-26',
  })
  const wrapper = mount(Exports, { global: { plugins: [[PrimeVue, { unstyled: true }]] } })
  await flushPromises()
  const filtered = wrapper.findAll('a').find(link => link.text() === 'Export filtered applications')!
  expect(Object.fromEntries(new URLSearchParams(filtered.attributes('href')!.split('?')[1]))).toEqual({
    company: 'Atelier & École', status: 'INTERVIEW', contract_type: 'CDI',
    date_from: '2026-11-01', date_to: '2026-11-26',
  })
  const all = wrapper.findAll('a').find(link => link.text() === 'Export all applications')!
  expect(all.attributes('href')).toBe('/api/exports/applications.csv')
  await wrapper.findAll('button').find(button => button.text() === 'Clear filters')!.trigger('click')
  await flushPromises()
  expect(wrapper.findAll('a').some(link => link.text() === 'Export filtered applications')).toBe(false)
  expect(all.attributes('href')).toBe('/api/exports/applications.csv')
})
