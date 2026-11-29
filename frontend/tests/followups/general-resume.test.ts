// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import Button from 'primevue/button'
import GeneralResume from '../../src/components/settings/GeneralResume.vue'
import * as api from '../../src/api'

vi.mock('../../src/api', async original => ({ ...await original<typeof import('../../src/api')>(), getGeneralResume: vi.fn(), uploadGeneralResume: vi.fn(), deleteGeneralResume: vi.fn() }))
enableAutoUnmount(afterEach)
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
beforeEach(() => { vi.clearAllMocks(); vi.mocked(api.getGeneralResume).mockResolvedValue(null) })

it('uploads and removes the shared CV with visible state', async () => {
  vi.mocked(api.uploadGeneralResume).mockResolvedValue({ filename: 'resume.pdf', status: 'available', truncated: false })
  vi.mocked(api.deleteGeneralResume).mockResolvedValue({ removed: true })
  const wrapper = mount(GeneralResume, { global }); await flushPromises()
  expect(wrapper.text()).toContain('No general CV uploaded.')
  expect(wrapper.find('input[type=file]').exists()).toBe(false)
  await wrapper.get('button[aria-label="Add CV"]').trigger('click')
  const input = wrapper.get('input[type=file]')
  const file = new File(['CV'], 'resume.pdf', { type: 'application/pdf' })
  Object.defineProperty(input.element, 'files', { value: [file] })
  await input.trigger('change')
  await wrapper.get('form').trigger('submit'); await flushPromises()
  expect(api.uploadGeneralResume).toHaveBeenCalledWith(file)
  expect(wrapper.text()).toContain('resume.pdf')
  expect(wrapper.find('input[type=file]').exists()).toBe(false)
  await wrapper.get('button[aria-label="Remove general CV"]').trigger('click'); await flushPromises()
  expect(api.deleteGeneralResume).toHaveBeenCalled()
  expect(wrapper.text()).toContain('No general CV uploaded.')
})

it('shows labeled actions and hides the file picker when a CV is already saved', async () => {
  vi.mocked(api.getGeneralResume).mockResolvedValue({ filename: 'existing.pdf', status: 'available', truncated: false })
  const wrapper = mount(GeneralResume, { global }); await flushPromises()
  const replace = wrapper.get('button[aria-label="Replace general CV"]')
  expect(replace.attributes('aria-expanded')).toBe('false')
  expect(wrapper.find('input[type=file]').exists()).toBe(false)
  expect(wrapper.findAllComponents(Button).map(button => button.props('label'))).toEqual(['Replace', 'Remove', 'Save CV', 'Cancel'])
  await replace.trigger('click')
  expect(wrapper.get('input[type=file]').isVisible()).toBe(true)
  await wrapper.findAll('button').find(button => button.text() === 'Cancel')!.trigger('click')
  expect(replace.attributes('aria-expanded')).toBe('false')
  expect(wrapper.find('input[type=file]').exists()).toBe(false)
})
