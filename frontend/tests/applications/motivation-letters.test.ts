// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import MotivationLetterEditor from '../../src/MotivationLetterEditor.vue'
import * as api from '../../src/api'
import * as ai from '../../src/aiConnections'

vi.mock('../../src/api', async original => ({ ...await original<typeof import('../../src/api')>(), getMotivationLetter: vi.fn(), renderMotivationLetter: vi.fn(), saveMotivationLetter: vi.fn(), generateMotivationLetter: vi.fn(), readMotivationLetter: vi.fn() }))
vi.mock('../../src/aiConnections', () => ({ getAIConnections: vi.fn(), getAIModels: vi.fn() }))
enableAutoUnmount(afterEach)
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
const context: api.LetterContext = { body: 'Dear Acme,\nAlex', template: 'Dear {company_name},\n{signature}', expected_context: 'context-1', preferences: { language: 'French', signature: 'Alex', tone: 'Professional' }, variables: [] }
const document = { id: 'letter-1', application_id: 'app-1', type: 'COVER_LETTER', filename: 'motivation-letter.pdf', storage_path: 'file.pdf', external_reference: null, created_at: '2026-12-17T12:00:00Z', updated_at: '2026-12-17T12:00:00Z' } as api.ApplicationDocument
function button(wrapper: ReturnType<typeof mount>, text: string) { return wrapper.findAll('button').find(b => b.text() === text)! }
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(api.getMotivationLetter).mockResolvedValue(context)
  vi.mocked(ai.getAIConnections).mockResolvedValue({ chatgpt: { can_use: true }, claude: { connected: false } } as ai.AIConnections)
  vi.mocked(ai.getAIModels).mockResolvedValue([{ id: 'model-1', name: 'Model' }])
  vi.mocked(api.generateMotivationLetter).mockResolvedValue({ body: 'Bonjour,\nAlex', expected_context: 'context-1' })
  vi.mocked(api.saveMotivationLetter).mockResolvedValue(document)
  vi.mocked(api.renderMotivationLetter).mockResolvedValue({ body: 'Dear Acme,\nAlex' })
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: vi.fn().mockResolvedValue(undefined) } })
})

it('generates a review preview in the posting language and attaches only after an explicit save', async () => {
  const wrapper = mount(MotivationLetterEditor, { props: { applicationId: 'app-1', documents: [] }, global })
  await flushPromises()
  await button(wrapper, 'Generate letter').trigger('click'); await flushPromises()
  expect(api.generateMotivationLetter).toHaveBeenCalledWith('app-1', expect.objectContaining({ language: '', body: context.body }))
  expect(api.saveMotivationLetter).not.toHaveBeenCalled()
  expect(wrapper.get<HTMLTextAreaElement>('textarea[aria-label="Motivation letter"]').element.value).toBe(context.body)
  await button(wrapper, 'Use generated letter').trigger('click')
  expect(wrapper.get<HTMLTextAreaElement>('textarea[aria-label="Motivation letter"]').element.value).toContain('Bonjour')
  await button(wrapper, 'Attach as PDF').trigger('click'); await flushPromises()
  expect(api.saveMotivationLetter).toHaveBeenCalledWith('app-1', 'Bonjour,\nAlex', 'pdf', 'context-1')
  expect(wrapper.emitted('changed')).toHaveLength(1)
  expect(wrapper.find('a[href*="/documents/letter-1/content"]').exists()).toBe(true)
})

it('retains edited text and reports a stale-context save failure', async () => {
  const wrapper = mount(MotivationLetterEditor, { props: { applicationId: 'app-1', documents: [] }, global })
  await flushPromises()
  await wrapper.get('textarea[aria-label="Motivation letter"]').setValue('My personal letter')
  vi.mocked(api.saveMotivationLetter).mockRejectedValue(new Error('The application changed. Refresh first.'))
  await button(wrapper, 'Attach as TXT').trigger('click'); await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('application changed')
  expect(wrapper.get<HTMLTextAreaElement>('textarea[aria-label="Motivation letter"]').element.value).toBe('My personal letter')
  expect(wrapper.emitted('changed')).toBeUndefined()
})

it('copies resolved text and gives a manual copy fallback when clipboard access fails', async () => {
  const wrapper = mount(MotivationLetterEditor, { props: { applicationId: 'app-1', documents: [] }, global })
  await flushPromises()
  await button(wrapper, 'Copy letter').trigger('click'); await flushPromises()
  expect(navigator.clipboard.writeText).toHaveBeenCalledWith('Dear Acme,\nAlex')
  vi.mocked(navigator.clipboard.writeText).mockRejectedValueOnce(new Error('Unavailable'))
  await button(wrapper, 'Copy letter').trigger('click'); await flushPromises()
  expect(wrapper.text()).toContain('Select and copy the letter text')
})

it('keeps generation optional when AI is disconnected and loads uploaded letter text safely', async () => {
  vi.mocked(ai.getAIConnections).mockResolvedValue({ chatgpt: { can_use: false }, claude: { connected: false } } as ai.AIConnections)
  vi.mocked(api.readMotivationLetter).mockResolvedValue({ body: 'Uploaded <script>plain text</script>' })
  const wrapper = mount(MotivationLetterEditor, { props: { applicationId: 'app-1', documents: [document] }, global })
  await flushPromises()
  expect(button(wrapper, 'Attach as TXT').attributes('disabled')).toBeUndefined()
  await wrapper.get('select').setValue('letter-1')
  await button(wrapper, 'Load letter').trigger('click'); await flushPromises()
  expect(wrapper.find('script').exists()).toBe(false)
  expect(wrapper.get<HTMLTextAreaElement>('textarea[aria-label="Motivation letter"]').element.value).toContain('<script>plain text</script>')
})
