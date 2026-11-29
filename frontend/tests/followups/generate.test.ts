// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import FollowUpGenerate from '../../src/components/followups/FollowUpGenerate.vue'
import * as connections from '../../src/aiConnections'
import * as api from '../../src/api'

vi.mock('../../src/aiConnections', () => ({ getAIConnections: vi.fn(), getAIModels: vi.fn() }))
vi.mock('../../src/api', async original => ({ ...await original<typeof import('../../src/api')>(), generateFollowUp: vi.fn(), importFollowUpAIResult: vi.fn() }))
enableAutoUnmount(afterEach)
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
const props = { applicationId: 'app', followupId: 'followup', revision: 2, instructions: 'Emphasize Python' }
const button = (wrapper: ReturnType<typeof mount>, label: string) => wrapper.findAll('button').find(b => b.text() === label)!
beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(connections.getAIConnections).mockResolvedValue({ chatgpt: { available: true, connected: true, can_use: true, account: null, email: null, accounts: [] }, claude: { available: true, connected: true, method: 'api_key' } })
  vi.mocked(connections.getAIModels).mockResolvedValue([{ id: 'model-1', name: 'Example model' }])
  vi.mocked(api.generateFollowUp).mockResolvedValue({ subject: 'Tailored subject', body: 'Tailored body', operation_id: 'operation', expected_revision: 2, provider: 'chatgpt', model: 'model-1' })
})

it('generates an editable preview and only applies it on review', async () => {
  const libraryDocumentIds = ['cv', 'letter']
  vi.mocked(api.generateFollowUp).mockImplementationOnce(async () => ({
    subject: 'Tailored subject', body: 'Tailored body', operation_id: 'operation', expected_revision: 2,
    provider: 'chatgpt', model: 'model-1', library_document_ids: libraryDocumentIds,
  }))
  const wrapper = mount(FollowUpGenerate, { props: { ...props, libraryDocumentIds }, global })
  await flushPromises()
  expect(wrapper.text()).toContain('Provider usage or API charges may apply')
  expect(api.generateFollowUp).not.toHaveBeenCalled()
  await button(wrapper, 'Generate with AI').trigger('click'); await flushPromises()
  expect(api.generateFollowUp).toHaveBeenCalledWith('app', 'followup', 'chatgpt', 'model-1', 2, libraryDocumentIds, 'Emphasize Python')
  expect(api.importFollowUpAIResult).not.toHaveBeenCalled()
  await wrapper.findAll('textarea')[2]!.setValue('Edited after review')
  await button(wrapper, 'Apply generated message').trigger('click'); await flushPromises()
  expect(api.importFollowUpAIResult).toHaveBeenCalledWith('app', 'followup', expect.objectContaining({ body: 'Edited after review', operation_id: 'operation', expected_revision: 2, library_document_ids: libraryDocumentIds }))
  expect(wrapper.emitted('changed')).toHaveLength(1)
})

it('retains the preview when application fails and supports choosing Claude', async () => {
  vi.mocked(api.importFollowUpAIResult).mockRejectedValue(new Error('Context changed'))
  const wrapper = mount(FollowUpGenerate, { props, global })
  await flushPromises()
  await wrapper.findAll('select')[0]!.setValue('claude'); await flushPromises()
  await button(wrapper, 'Generate with AI').trigger('click'); await flushPromises()
  expect(api.generateFollowUp).toHaveBeenCalledWith('app', 'followup', 'claude', 'model-1', 2, undefined, 'Emphasize Python')
  await button(wrapper, 'Apply generated message').trigger('click'); await flushPromises()
  expect(wrapper.text()).toContain('Context changed')
  expect(wrapper.findAll('textarea')[2]!.element.value).toBe('Tailored body')
})

it('discards an in-flight preview when refinement instructions change', async () => {
  let complete!: (value: api.GeneratedFollowUp) => void
  vi.mocked(api.generateFollowUp).mockReturnValueOnce(new Promise(resolve => { complete = resolve }))
  const wrapper = mount(FollowUpGenerate, { props, global })
  await flushPromises()
  await button(wrapper, 'Generate with AI').trigger('click')
  await wrapper.setProps({ instructions: 'Different direction' })
  complete({ subject: 'Old', body: 'Old', operation_id: 'op', expected_revision: 2, provider: 'chatgpt', model: 'model-1' })
  await flushPromises()
  expect(wrapper.text()).toContain('Instructions changed. Generate again')
  expect(wrapper.text()).not.toContain('Apply generated message')
})
