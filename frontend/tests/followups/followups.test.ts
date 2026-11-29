// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import TemplateField from '../../src/components/shared/TemplateField.vue'
import FollowUpEditor from '../../src/FollowUpEditor.vue'
import FollowUps from '../../src/FollowUps.vue'
import * as api from '../../src/api'

vi.mock('../../src/api', async original => ({ ...await original<typeof import('../../src/api')>(), getFollowUpMessageVersions: vi.fn(), getRecipientState: vi.fn(), getRecipientQueue: vi.fn(), getOutcomeReviews: vi.fn(), getFollowUpAIResults: vi.fn(), createNote: vi.fn(), getFollowUpAgentStatus: vi.fn(), getIntegrationStatus: vi.fn(), draftSavedFollowUp: vi.fn(), getRenderedFollowUp: vi.fn(), queueFollowUpDraft: vi.fn(), getTemplateVariables: vi.fn(), updateFollowUp: vi.fn(), getFollowUpAIRequest: vi.fn(), listLibraryDocuments: vi.fn(), listDocuments: vi.fn(), getGeneralResume: vi.fn(), getFollowUps: vi.fn(), getFollowUpNotices: vi.fn(), getWork: vi.fn(), getApplication: vi.fn(), readFollowUpNotice: vi.fn() }))
enableAutoUnmount(afterEach)
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
const variables = [{ key: 'company_name', label: 'Company name', group: 'Application', aliases: [] }, { key: 'position_name', label: 'Position name', group: 'Application', aliases: [] }]
const app = { id: 'job-1', company: 'Example', job_title: 'Engineer', followup_paused: false, followup_customization: {}, followup_instructions: '' } as api.Application
const item: api.FollowUp = { id: 'followup-1', application_id: app.id, sequence_number: 1, due_at: '2026-10-08T07:00:00Z', status: 'PREPARED', is_automatic: true, template_reference: null, sent_at: null, channel: 'EMAIL', subject: 'Checking in', body: 'Hello Example,\nAlex', instructions: '', template_snapshot: {}, variable_snapshot: {}, customization: {}, revision: 3, approved_revision: null, prepared_at: null, updated_at: '2026-10-01T07:00:00Z', snoozed_until: null, archived_at: null }
function button(wrapper: ReturnType<typeof mount>, text: string) { return wrapper.findAll('button').find(b => b.text() === text)! }
beforeEach(() => {
  vi.clearAllMocks()
  vi.stubGlobal('matchMedia', vi.fn().mockImplementation(query => ({ matches: false, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn() })))
  vi.mocked(api.getTemplateVariables).mockResolvedValue(variables)
  vi.mocked(api.getFollowUpMessageVersions).mockResolvedValue({ current_language: 'en', versions: [] })
  vi.mocked(api.updateFollowUp).mockResolvedValue(item)
  vi.mocked(api.getFollowUps).mockResolvedValue({ items: [{ ...item, application: app }], total: 1, page: 1, page_size: 20 })
  vi.mocked(api.getFollowUpNotices).mockResolvedValue([])
  vi.mocked(api.getOutcomeReviews).mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20 })
  vi.mocked(api.getFollowUpAIResults).mockResolvedValue([])
  vi.mocked(api.listLibraryDocuments).mockResolvedValue([])
  vi.mocked(api.getGeneralResume).mockResolvedValue(null)
  vi.mocked(api.listDocuments).mockResolvedValue([])
  vi.mocked(api.getRecipientState).mockResolvedValue({ job: null, candidates: [], missing_followups: 0, followups: [] })
  vi.mocked(api.getRecipientQueue).mockResolvedValue({ queued: 0, running: 0, failed: 0, missing_followups: 0, concurrency_limit: 5, available: true })
  vi.mocked(api.getWork).mockResolvedValue({ followups: [item], notes: [], tasks: [], followup_delay_days: 7, max_followup_suggestions: 2 })
  vi.mocked(api.getApplication).mockResolvedValue(app)
  vi.mocked(api.getFollowUpAgentStatus).mockResolvedValue({ active: false, can_draft: false })
  vi.mocked(api.getIntegrationStatus).mockResolvedValue({ mail: { connected: false }, calendar: { connected: false } })
  vi.mocked(api.getRenderedFollowUp).mockResolvedValue({ subject: { text: item.subject, missing: [], unknown: [] }, body: { text: item.body, missing: [], unknown: [] }, variables: {}, revision: item.revision })
  window.location.hash = '#/followups'
})
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('renders queue target colours per message without turning earlier sent history into a sent draft', async () => {
  vi.mocked(api.getFollowUps).mockResolvedValue({ items: [
    { ...item, id: 'unknown', application: { ...app, followup_target_status: 'SENT', has_potential_recipients: false } },
    { ...item, id: 'potential', application: { ...app, has_potential_recipients: true } },
    { ...item, id: 'confirmed', recipient_email: 'hr@example.com', application: app },
    { ...item, id: 'sent', status: 'SENT', application: app },
    { ...item, id: 'phone', channel: 'PHONE', application: app },
  ], total: 5, page: 1, page_size: 20 })
  const wrapper = mount(FollowUps, { global })
  await flushPromises()
  expect(wrapper.findAll('.queue .pi-envelope')).toHaveLength(4)
  for (const status of ['unknown', 'potential', 'confirmed', 'sent']) expect(wrapper.find(`.queue .target-${status}`).exists()).toBe(true)
  expect(wrapper.findAll('.queue .target-sent')).toHaveLength(1)
})

it('highlights variables while keeping pasted markup plain text', () => {
  const wrapper = mount(TemplateField, { props: { modelValue: 'Hello {company_name} <script>alert(1)</script>', label: 'Message', variables } })
  expect(wrapper.get('mark').text()).toBe('{company_name}')
  expect(wrapper.find('script').exists()).toBe(false)
  expect(wrapper.get('textarea').element.value).toContain('<script>')
})

it('searches the variable picker and replaces selected text without losing the rest', async () => {
  const wrapper = mount(TemplateField, { props: { modelValue: 'Hello NAME!', label: 'Message', variables } })
  wrapper.get('textarea').element.setSelectionRange(6, 10)
  await button(wrapper, 'Insert variable').trigger('click')
  await wrapper.get('input[type="search"]').setValue('company')
  expect(wrapper.findAll('.variable-list button')).toHaveLength(1)
  await wrapper.get('.variable-list button').trigger('click')
  expect(wrapper.emitted('update:modelValue')?.[0]).toEqual(['Hello {company_name}!'])
})

it('requires saving edits before approval and includes the loaded revision when saving', async () => {
  const wrapper = mount(FollowUpEditor, { props: { item, application: app }, global })
  await flushPromises()
  await wrapper.get('textarea[aria-label="Follow-up message"]').setValue('Updated message')
  expect(button(wrapper, 'Write to draft').attributes('disabled')).toBeDefined()
  await button(wrapper, 'Reschedule').trigger('click')
  expect(api.updateFollowUp).not.toHaveBeenCalled()
  expect(wrapper.text()).toContain('Save your message edits')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(api.updateFollowUp).toHaveBeenCalledWith(app.id, item.id, expect.objectContaining({ body: 'Updated message', expected_revision: 3 }))
})

it('retains edited text after a conflicting save', async () => {
  vi.mocked(api.updateFollowUp).mockRejectedValue(new Error('Changed in another session'))
  const wrapper = mount(FollowUpEditor, { props: { item, application: app }, global })
  await flushPromises()
  await wrapper.get('textarea[aria-label="Follow-up message"]').setValue('Keep this text')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect((wrapper.get('textarea[aria-label="Follow-up message"]').element as HTMLTextAreaElement).value).toBe('Keep this text')
  expect(wrapper.text()).toContain('Changed in another session')
})

it('offers selectable copy fallback without recording a send', async () => {
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error('Denied')) } })
  const wrapper = mount(FollowUpEditor, { props: { item, application: app }, global })
  await flushPromises()
  await button(wrapper, 'Copy message').trigger('click')
  await flushPromises()
  expect((wrapper.get('textarea[readonly]').element as HTMLTextAreaElement).value).toBe(item.body)
  expect(api.updateFollowUp).not.toHaveBeenCalled()
})

it('shows the default CV and copies the tailoring request with the selected library CV', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
  vi.mocked(api.getGeneralResume).mockResolvedValue({ filename: 'general.pdf', status: 'available', truncated: false })
  vi.mocked(api.listLibraryDocuments).mockResolvedValue([{ id: 'cv', filename: 'cv.pdf', type: 'CV', status: 'available', size_bytes: 500, truncated: false, created_at: '2026-10-01T07:00:00Z' }])
  vi.mocked(api.getFollowUpAIRequest).mockResolvedValue({ expected_revision: 3, tailoring_evidence: { posting: { description: 'Build data systems', requirements: null, url: null }, documents: [{ id: 'cv', filename: 'cv.pdf', scope: 'library', status: 'available', text: 'CV evidence' }], documents_total: 0, document_limit: 6 } })
  const wrapper = mount(FollowUpEditor, { props: { item, application: app }, global })
  await flushPromises()
  expect(wrapper.findAll('[role=tab]').map(tab => tab.text())).not.toContain('AI assistance')
  await button(wrapper, 'Craft with agent').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('includes those private document contents')
  expect(wrapper.text()).toContain('No documents are attached to this application.')
  expect(wrapper.get('.reference-default').text()).toContain('general.pdf')
  expect(wrapper.get('.reference-default').text()).toContain('Included by default')
  await wrapper.get('textarea[placeholder*="Python"]').setValue('Focus on data pipelines')
  await wrapper.get('.library-picker input[type=checkbox]').setValue(true)
  expect(wrapper.get('.reference-default').text()).toContain('Replaced by the selected CV for this draft')
  await button(wrapper, 'Check tailoring sources').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('Library document: cv.pdf — Text available')
  expect(wrapper.text()).not.toContain('CV evidence')
  await button(wrapper, 'Copy tailoring request').trigger('click')
  await flushPromises()
  expect(api.getFollowUpAIRequest).toHaveBeenCalledTimes(4)
  expect(api.getFollowUpAIRequest).toHaveBeenLastCalledWith(app.id, item.id, ['cv'])
  expect(writeText).toHaveBeenCalledWith(expect.stringContaining('CV evidence'))
  expect(writeText).toHaveBeenCalledWith(expect.stringContaining('Focus on data pipelines'))
  expect(api.updateFollowUp).not.toHaveBeenCalled()
})

it('keeps unsaved job instructions when the saved message reloads', async () => {
  const wrapper = mount(FollowUpEditor, { props: { item, application: app }, global })
  await flushPromises()
  await wrapper.findAll('[role=tab]').find(tab => tab.text() === 'Schedule')!.trigger('click')
  const reminders = wrapper.get('.schedule-controls')
  await reminders.get('textarea').setValue('Mention the recruiter conversation')
  await wrapper.setProps({ item: { ...item, revision: 4, body: 'Saved message update' } })
  expect(reminders.get('textarea').element.value).toBe('Mention the recruiter conversation')
})

it('opens exact follow-up deep links and requests server filters', async () => {
  window.location.hash = `#/followups/${app.id}/${item.id}`
  const wrapper = mount(FollowUps, { global })
  await flushPromises()
  expect(wrapper.findComponent(FollowUpEditor).exists()).toBe(true)
  expect(wrapper.find('.queue').exists()).toBe(false)
  window.location.hash = '#/followups'
  window.dispatchEvent(new Event('hashchange'))
  await flushPromises()
  await wrapper.get('input[type="search"]').setValue('Example')
  await wrapper.get('form.filters').trigger('submit')
  await flushPromises()
  expect(api.getFollowUps).toHaveBeenLastCalledWith(expect.stringContaining('q=Example'))
  expect(wrapper.findAll('.queue a')[0]?.attributes('href')).toBe(`#/followups/${app.id}/${item.id}`)
})

it('defaults to missing-recipient follow-ups and applies every message state immediately', async () => {
  const wrapper = mount(FollowUps, { global })
  await flushPromises()
  const state = wrapper.findAll('label').find(label => label.text().startsWith('State'))!.get('select')
  expect(state.get('option[value="NOT_READY"]').text()).toBe('Not ready')
  expect(new URLSearchParams(vi.mocked(api.getFollowUps).mock.lastCall![0]).get('status')).toBe('NOT_READY')
  expect(state.find('option[value=""]').exists()).toBe(false)
  for (const value of ['PREPARED', 'READY', 'SENT', 'NOT_READY']) {
    await state.setValue(value)
    await flushPromises()
    const query = new URLSearchParams(vi.mocked(api.getFollowUps).mock.lastCall![0])
    expect(query.get('status')).toBe(value)
    expect(query.get('page')).toBe('1')
  }
})

it('resets pagination when the state changes and preserves the other filters', async () => {
  vi.mocked(api.getFollowUps).mockResolvedValue({ items: [{ ...item, application: app }], total: 41, page: 1, page_size: 20 })
  const wrapper = mount(FollowUps, { global })
  await flushPromises()
  const select = (name: string) => wrapper.findAll('label').find(label => label.text().startsWith(name))!.get('select')
  await wrapper.get('input[type="search"]').setValue('Example & Company')
  await select('Recipient').setValue('assigned')
  await select('Due').setValue('upcoming')
  await select('Job reminders').setValue('true')
  await wrapper.get('input[type="checkbox"]').setValue(true)
  await flushPromises()
  await wrapper.get('.queue button[aria-label="Next Page"]').trigger('click')
  await flushPromises()
  expect(new URLSearchParams(vi.mocked(api.getFollowUps).mock.lastCall![0]).get('page')).toBe('2')
  await select('State').setValue('READY')
  await flushPromises()
  expect(Object.fromEntries(new URLSearchParams(vi.mocked(api.getFollowUps).mock.lastCall![0]))).toEqual({
    page: '1', page_size: '20', status: 'READY', due: 'upcoming', q: 'Example & Company',
    archived: 'true', recipient: 'assigned', paused: 'true',
  })
})

it('shows recipient filtering only on the message list that it actually filters', async () => {
  const wrapper = mount(FollowUps, { global })
  await flushPromises()
  await wrapper.findAll('[role=tab]').find(tab => tab.text().startsWith('Recipients'))!.trigger('click')
  expect(wrapper.findAll('select').filter(select => select.isVisible())).toHaveLength(0)
  await wrapper.findAll('[role=tab]').find(tab => tab.text().startsWith('Messages'))!.trigger('click')
  const filters = wrapper.get('.queue-filters')
  ;(filters.element as HTMLDetailsElement).open = true
  await filters.trigger('toggle')
  expect(filters.findAll('select').filter(select => select.isVisible()).length).toBeGreaterThan(0)
})

it('groups due notices and dismisses only the notices', async () => {
  vi.mocked(api.getFollowUpNotices).mockResolvedValue([{ id: 'notice-1', followup: item, application: app }])
  vi.mocked(api.readFollowUpNotice).mockResolvedValue({ read: true })
  const wrapper = mount(FollowUps, { global })
  await flushPromises()
  expect(wrapper.text()).toContain('1 follow-up reminders need attention')
  await button(wrapper, 'Dismiss these notices').trigger('click')
  await flushPromises()
  expect(api.readFollowUpNotice).toHaveBeenCalledWith('notice-1')
  expect(api.updateFollowUp).not.toHaveBeenCalled()
})

it('autocompletes a typed variable at the caret and preserves surrounding text', async () => {
  const wrapper = mount(TemplateField, { props: { modelValue: 'Hi {comp!', label: 'Message', variables } })
  const input = wrapper.get('textarea')
  input.element.setSelectionRange(8, 8)
  await input.trigger('input')
  expect(wrapper.findAll('[role="option"]')).toHaveLength(1)
  expect(wrapper.get('[role="option"]').text()).toContain('company_name')
  await input.trigger('keydown', { key: 'Enter' })
  expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['Hi {company_name}!'])
  expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
})

it('dismisses inline suggestions with Escape and closes them after a completed variable', async () => {
  const wrapper = mount(TemplateField, { props: { modelValue: '{', label: 'Message', variables } })
  const input = wrapper.get('textarea')
  input.element.setSelectionRange(1, 1)
  await input.trigger('input')
  expect(wrapper.findAll('[role="option"]')).toHaveLength(2)
  await input.trigger('keydown', { key: 'Escape' })
  expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
  await input.setValue('{company_name}')
  expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
})

it('disables draft requests without an active permitted agent and hides removed controls', async () => {
  const wrapper = mount(FollowUpEditor, { props: { item, application: app }, global })
  await flushPromises()
  expect(button(wrapper, 'Write to draft').attributes('disabled')).toBeDefined()
  expect(wrapper.text()).not.toContain('Tone')
  expect(wrapper.text()).not.toContain('Sent or completed at')
  expect(wrapper.find('section[aria-label="Follow-up email language"] select').exists()).toBe(true)
  expect(api.queueFollowUpDraft).not.toHaveBeenCalled()
})

it('queues an agent task once with the saved revision and never marks ready', async () => {
  vi.mocked(api.getFollowUpAgentStatus).mockResolvedValue({ active: true, can_draft: true })
  vi.mocked(api.queueFollowUpDraft).mockResolvedValue({ id: 'task-1' } as api.Task)
  const wrapper = mount(FollowUpEditor, { props: { item: { ...item, recipient_email: 'recruiter@example.com' }, application: app }, global })
  await flushPromises()
  await button(wrapper, 'Queue draft with agent').trigger('click')
  await flushPromises()
  expect(api.queueFollowUpDraft).toHaveBeenCalledWith(app.id, item.id, item.revision)
  expect(api.updateFollowUp).not.toHaveBeenCalled()
  expect(button(wrapper, 'Queue draft with agent').attributes('disabled')).toBeDefined()
  await wrapper.setProps({ item: { ...item, id: 'followup-2', sequence_number: 2, recipient_email: 'recruiter@example.com' } })
  expect(button(wrapper, 'Queue draft with agent').attributes('disabled')).toBeUndefined()
})

it('writes the saved follow-up directly to Gmail even without an active agent', async () => {
  vi.mocked(api.getIntegrationStatus).mockResolvedValue({ mail: { connected: true }, calendar: { connected: false } })
  const url = 'https://mail.google.com/mail/u/0/#drafts/test'
  vi.mocked(api.draftSavedFollowUp).mockResolvedValue({ location: 'MAILBOX', note_id: null, message_reference: url, message: 'Saved' })
  const wrapper = mount(FollowUpEditor, { props: { item: { ...item, recipient_email: 'recruiter@example.com' }, application: app }, global })
  await flushPromises()
  const draft = button(wrapper, 'Write to draft')
  expect(draft.attributes('disabled')).toBeUndefined()
  await draft.trigger('click')
  await flushPromises()
  expect(api.draftSavedFollowUp).toHaveBeenCalledWith(app.id, item.id, item.revision)
  expect(api.queueFollowUpDraft).not.toHaveBeenCalled()
  expect(api.updateFollowUp).not.toHaveBeenCalled()
  expect(wrapper.get(`a[href="${url}"]`).text()).toBe('Open Gmail draft')
  expect(draft.attributes('disabled')).toBeDefined()
})

it('copies resolved values and refuses unresolved variables', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
  const tagged = { ...item, body: 'Hello {company_name}' }
  vi.mocked(api.getRenderedFollowUp).mockResolvedValue({ subject: { text: item.subject, missing: [], unknown: [] }, body: { text: 'Hello Example', missing: [], unknown: [] }, variables: {}, revision: item.revision })
  const wrapper = mount(FollowUpEditor, { props: { item: tagged, application: app }, global })
  await flushPromises()
  await button(wrapper, 'Copy message').trigger('click')
  await flushPromises()
  expect(writeText).toHaveBeenCalledWith('Hello Example')
  vi.mocked(api.getRenderedFollowUp).mockResolvedValue({ subject: { text: item.subject, missing: [], unknown: [] }, body: { text: '{contact_name}', missing: ['contact_name'], unknown: [] }, variables: {}, revision: item.revision })
  writeText.mockClear()
  await button(wrapper, 'Copy message').trigger('click')
  await flushPromises()
  expect(writeText).not.toHaveBeenCalled()
  expect(wrapper.text()).toContain('contact_name')
})

it('opens the crafting dialog beside the editor and lists attached documents with their availability', async () => {
  vi.mocked(api.listDocuments).mockResolvedValue([{ id: 'doc-1', application_id: app.id, type: 'CV', filename: 'resume.pdf', storage_path: 'resume.pdf', external_reference: null, created_at: '2026-10-01', updated_at: '2026-10-01' }, { id: 'doc-2', application_id: app.id, type: 'COVER_LETTER', filename: 'letter-link', storage_path: null, external_reference: 'https://example.test', created_at: '2026-10-01', updated_at: '2026-10-01' }])
  vi.mocked(api.getFollowUpAIRequest).mockResolvedValue({ expected_revision: 3, instructions: 'Use the template.', tailoring_evidence: { posting: { description: null, requirements: null, url: null }, documents: [{ id: 'doc-1', filename: 'resume.pdf', scope: 'application', status: 'available', truncated: false }, { id: 'doc-2', filename: 'letter-link', scope: 'application', status: 'reference', truncated: false }], documents_total: 2, document_limit: 6 } })
  const wrapper = mount(FollowUpEditor, { props: { item, application: app }, global })
  await flushPromises()
  expect(wrapper.find('[role=dialog]').exists()).toBe(false)
  await button(wrapper, 'Craft with agent').trigger('click'); await flushPromises()
  const dialog = wrapper.get('[role=dialog]')
  expect(dialog.text()).toContain('resume.pdf · Resume or CV — Text available')
  expect(dialog.text()).toContain('letter-link · Motivation letter — Linked reference')
  expect(dialog.text()).toContain('Instructions for this refinement')
  expect(api.updateFollowUp).not.toHaveBeenCalled()
})
