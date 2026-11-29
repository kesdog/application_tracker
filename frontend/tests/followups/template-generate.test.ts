// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import TemplateGenerate from '../../src/components/settings/TemplateGenerate.vue'
import * as connections from '../../src/aiConnections'
import * as api from '../../src/api'
vi.mock('../../src/aiConnections', () => ({ getAIConnections: vi.fn(), getAIModels: vi.fn() }))
vi.mock('../../src/api', async original => ({ ...await original<typeof import('../../src/api')>(), generateFollowUpTemplate: vi.fn() }))
enableAutoUnmount(afterEach)
const props = { subject: 'Hello {company}', body: 'Current template', language: 'English', tone: 'Brief', instructions: 'Be polite' }
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(connections.getAIConnections).mockResolvedValue({ chatgpt: { available: true, connected: true, can_use: true, account: null, email: null, accounts: [] }, claude: { available: true, connected: false, method: 'api_key' } })
  vi.mocked(connections.getAIModels).mockResolvedValue([{ id: 'model-1', name: 'Example' }])
  vi.mocked(api.generateFollowUpTemplate).mockResolvedValue({ subject: 'Updated {company}', body: 'Updated template' })
})
it('generates an editable template preview only applied on request', async () => {
  const wrapper = mount(TemplateGenerate, { props, global })
  await flushPromises()
  await wrapper.findAll('button').find(button => button.text() === 'Generate template with AI')!.trigger('click')
  await flushPromises()
  expect(api.generateFollowUpTemplate).toHaveBeenCalledWith(expect.objectContaining({ subject: props.subject, model: 'model-1' }))
  expect(wrapper.emitted('apply')).toBeUndefined()
  await wrapper.findAll('textarea')[1]!.setValue('Edited preview')
  await wrapper.findAll('button').find(button => button.text() === 'Use template preview')!.trigger('click')
  expect(wrapper.emitted('apply')?.[0]).toEqual([{ subject: 'Updated {company}', body: 'Edited preview' }])
})
it('rejects a preview if the template changes during generation', async () => {
  let resolve!: (value: { subject: string; body: string }) => void
  vi.mocked(api.generateFollowUpTemplate).mockReturnValueOnce(new Promise(r => { resolve = r }))
  const wrapper = mount(TemplateGenerate, { props, global })
  await flushPromises()
  await wrapper.findAll('button').find(button => button.text() === 'Generate template with AI')!.trigger('click')
  await wrapper.setProps({ body: 'Newer edits' })
  resolve({ subject: 'Old', body: 'Old' }); await flushPromises()
  expect(wrapper.text()).toContain('The template changed')
  expect(wrapper.emitted('apply')).toBeUndefined()
})
