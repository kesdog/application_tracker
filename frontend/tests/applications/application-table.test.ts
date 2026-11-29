// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import ApplicationTable from '../../src/components/applications/ApplicationTable.vue'
import Applications from '../../src/Applications.vue'
import ActiveApplicationFilters from '../../src/components/applications/ActiveApplicationFilters.vue'
import { appliedFilters, blankFilters } from '../../src/applicationFilters'
import { resetTablePreferences, tablePreferences, updateTablePreferences } from '../../src/settings/tablePreferences'
import { getDashboard, listApplications, type Application, type DashboardData } from '../../src/api'

vi.mock('../../src/api', async importOriginal => ({ ...await importOriginal<typeof import('../../src/api')>(), listApplications: vi.fn(), getDashboard: vi.fn(), getApplicationSync: vi.fn().mockResolvedValue({ state: 'IDLE' }) }))
enableAutoUnmount(afterEach)
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
const emptyDashboard: DashboardData = { counts: { active_applications: 0, followups_due: 0, followups_overdue: 0, tasks_due: 0, tasks_overdue: 0, upcoming_interviews: 0 }, upcoming: [], due_followups: [], overdue_followups: [], recent_activity: [] }
const application = (index: number): Application => ({ id: String(index), revision: 1, company: `Company ${String(index).padStart(2, '0')}`, job_title: `Engineer ${index}`, date_applied: `2026-10-${String(index + 1).padStart(2, '0')}`, status: 'SUBMITTED', outcome: null, job_url: null, email_reference: null, phone_number: null, contact_type: 'EMAIL', location: 'Paris', remote_policy: 'HYBRID', contract_type: 'CDI', source: 'OTHER', description: null, requirements: null, posting_status: 'LIVE', posting_last_checked_at: null, posting_http_status: null, posting_final_url: null, posting_check_method: null, posting_check_reason: null, posting_check_failures: 0, followup_delay_days: null, max_followup_suggestions: null, deleted_at: null, duplicate_warnings: [] })
beforeEach(() => {
  vi.stubGlobal('matchMedia', vi.fn().mockImplementation(query => ({ matches: false, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn() })))
  resetTablePreferences()
  Object.assign(appliedFilters, blankFilters())
  window.location.hash = '#/applications'
  vi.mocked(listApplications).mockReset().mockResolvedValue([application(0)])
  vi.mocked(getDashboard).mockReset().mockResolvedValue(emptyDashboard)
})
afterEach(() => { resetTablePreferences(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('sorts the entire result set before pagination and keeps focus links and core columns', async () => {
  updateTablePreferences({ pageSize: 10, columns: [] })
  const wrapper = mount(ApplicationTable, { props: { applications: Array.from({ length: 12 }, (_, i) => application(i)), dashboard: emptyDashboard, overdueIds: new Set<string>(), loading: false, hasFilters: false, error: false }, global })
  expect(wrapper.findAll('tbody tr')).toHaveLength(10)
  expect(wrapper.findAll('tbody a')[0]!.attributes('href')).toBe('#/applications/11')
  expect(wrapper.findAll('thead th').map(cell => cell.text())).toEqual(['Date applied', 'Company', 'Position', 'Status'])
  await wrapper.get('button[aria-label="Next Page"]').trigger('click')
  expect(wrapper.findAll('tbody tr')).toHaveLength(2)
  await wrapper.findAll('thead th')[1]!.trigger('click')
  expect(wrapper.findAll('tbody a')[0]!.attributes('href')).toBe('#/applications/0')
  updateTablePreferences({ columns: ['nextAction'], density: 'comfortable' })
  await flushPromises()
  expect(wrapper.classes()).toContain('density-comfortable')
  expect(wrapper.text()).toContain('Next action')
})

it('shows a tick and completed follow-up count even when optional columns are hidden', async () => {
  updateTablePreferences({ columns: [] })
  const wrapper = mount(ApplicationTable, { props: { applications: [{ ...application(0), completed_followup_count: 2 }, application(1)], dashboard: emptyDashboard, overdueIds: new Set<string>(), loading: false, hasFilters: false, error: false }, global })
  expect(wrapper.findAll('.completed-followups')).toHaveLength(1)
  expect(wrapper.get('.completed-followups').attributes('aria-label')).toBe('2 completed follow-ups')
  expect(wrapper.get('.completed-followups').text()).toBe('2')
  expect(wrapper.find('.completed-followups .pi-check').exists()).toBe(true)
  await wrapper.setProps({ applications: [{ ...application(0), completed_followup_count: 1 }] })
  expect(wrapper.get('.completed-followups').attributes('title')).toBe('1 completed follow-up')
  await wrapper.setProps({ applications: [{ ...application(0), completed_followup_count: 0 }] })
  expect(wrapper.find('.completed-followups').exists()).toBe(false)
})

it('keeps target readiness visible with optional columns hidden', () => {
  updateTablePreferences({ columns: [] })
  const statuses = ['UNKNOWN', 'POTENTIAL', 'CONFIRMED', 'SENT'] as const
  const wrapper = mount(ApplicationTable, { props: { applications: statuses.map((followup_target_status, index) => ({ ...application(index), followup_target_status })), dashboard: emptyDashboard, overdueIds: new Set<string>(), loading: false, hasFilters: false, error: false }, global })
  for (const status of statuses) expect(wrapper.find(`.followup-target.target-${status.toLowerCase()}`).exists()).toBe(true)
})

it('preserves active filters on a failed removal and refreshes the applied query on SSE invalidation', async () => {
  Object.assign(appliedFilters, { status: 'INTERVIEW', company: 'Example' })
  const wrapper = mount(Applications, { global })
  await flushPromises()
  const filterButton = wrapper.get('button[aria-controls][aria-expanded="false"]')
  const filterPanel = wrapper.get(`[id="${filterButton.attributes('aria-controls')}"]`)
  expect(filterPanel.isVisible()).toBe(false)
  await filterButton.trigger('click')
  expect(filterButton.attributes('aria-expanded')).toBe('true')
  expect(filterPanel.isVisible()).toBe(true)
  vi.mocked(listApplications).mockRejectedValueOnce(new Error('offline'))
  await wrapper.get('button[aria-label="Remove Status: Interview"]').trigger('click')
  await flushPromises()
  expect(wrapper.getComponent(ActiveApplicationFilters).text()).toContain('Status: Interview')
  expect(appliedFilters.status).toBe('INTERVIEW')
  window.dispatchEvent(new Event('tracker:invalidate'))
  await flushPromises()
  expect(listApplications).toHaveBeenLastCalledWith(expect.objectContaining({ status: 'INTERVIEW', company: 'Example' }))
  await wrapper.get('button[aria-label="Remove Status: Interview"]').trigger('click')
  await flushPromises()
  expect(listApplications).toHaveBeenLastCalledWith(expect.objectContaining({ status: '', company: 'Example' }))
  expect(appliedFilters.status).toBe('')
  expect(wrapper.getComponent(ActiveApplicationFilters).text()).not.toContain('Status: Interview')
})

it('ignores an older response after a newer invalidation finishes', async () => {
  let resolveOld!: (value: Application[]) => void
  vi.mocked(listApplications).mockReturnValueOnce(new Promise(resolve => { resolveOld = resolve }))
  const wrapper = mount(Applications, { global })
  window.dispatchEvent(new Event('tracker:invalidate'))
  await flushPromises()
  resolveOld([application(1)])
  await flushPromises()
  expect(wrapper.find('a[href="#/applications/0"]').exists()).toBe(true)
  expect(wrapper.find('a[href="#/applications/1"]').exists()).toBe(false)
})

it('opens the whole record with mouse and keyboard while preserving external links', async () => {
  updateTablePreferences({ columns: ['source'] })
  const record = { ...application(0), job_title: 'CDI - Engineer', job_url: 'https://example.com/job' }
  const wrapper = mount(ApplicationTable, { props: { applications: [record], dashboard: emptyDashboard, overdueIds: new Set<string>(), loading: false, hasFilters: false, error: false }, global })
  expect(wrapper.get('a.position').text()).toBe('Engineer')
  expect(wrapper.find('.pi-file-check').exists()).toBe(true)
  await wrapper.get('tbody td').trigger('click')
  expect(window.location.hash).toBe('#/applications/0')
  window.location.hash = '#/applications'
  await wrapper.get('tbody tr').trigger('keydown', { key: 'Enter' })
  expect(window.location.hash).toBe('#/applications/0')
  window.location.hash = '#/applications'
  await wrapper.get('a[target="_blank"]').trigger('click')
  expect(window.location.hash).toBe('#/applications')
})

it('keeps one direct email action under each position even with the source column hidden', async () => {
  updateTablePreferences({ columns: [] })
  const direct = 'https://mail.google.com/mail/?authuser=owner%40example.com#all/abc123'
  const record = { ...application(0), email_reference: `Application subject\n${direct}\nhttps://mail.google.com/mail/?authuser=owner%40example.com#all/def456` }
  const wrapper = mount(ApplicationTable, { props: { applications: [record], dashboard: emptyDashboard, overdueIds: new Set<string>(), loading: false, hasFilters: false, error: false }, global })
  const links = wrapper.findAll('.application-email a')
  expect(links).toHaveLength(1)
  expect(links[0].text()).toBe('Open email')
  expect(links[0].attributes('href')).toBe(direct)
  expect(links[0].attributes('target')).toBe('_blank')
  expect(links[0].attributes('rel')).toBe('noopener noreferrer')
  expect(links[0].attributes('aria-label')).toContain('Engineer 0 at Company 00')
  await links[0].trigger('click')
  expect(window.location.hash).toBe('#/applications')
})

it('uses paginated cards on phones with the same record links, status and optional details', async () => {
  vi.stubGlobal('matchMedia', vi.fn().mockImplementation(query => ({ matches: true, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn() })))
  updateTablePreferences({ pageSize: 10, columns: ['location', 'contract', 'source'] })
  const records = Array.from({ length: 12 }, (_, index) => ({ ...application(index), job_url: 'https://example.com/posting', completed_followup_count: index === 11 ? 2 : 0 }))
  const wrapper = mount(ApplicationTable, { props: { applications: records, dashboard: emptyDashboard, overdueIds: new Set(['11']), loading: false, hasFilters: false, error: false }, global })
  expect(wrapper.find('table').exists()).toBe(false)
  expect(wrapper.findAll('.application-card')).toHaveLength(10)
  const newest = wrapper.get('.application-card')
  expect(newest.get('.position').attributes('href')).toBe('#/applications/11')
  expect(newest.classes()).toContain('card-overdue')
  expect(newest.text()).toContain('Paris')
  expect(newest.get('time').attributes('datetime')).toBe('2026-10-12')
  expect(newest.get('.completed-followups').attributes('aria-label')).toBe('2 completed follow-ups')
  expect(newest.get('a[target="_blank"]').attributes('rel')).toBe('noopener noreferrer')
  await wrapper.get('button[aria-label="Next Page"]').trigger('click')
  expect(wrapper.findAll('.application-card')).toHaveLength(2)
  expect(wrapper.get('.position').attributes('href')).toBe('#/applications/1')
  updateTablePreferences({ pageSize: 20 })
  await flushPromises()
  expect(wrapper.findAll('.application-card')).toHaveLength(12)
})

it('lets phone users switch to a persistent scrollable table and back without losing record details', async () => {
  vi.stubGlobal('matchMedia', vi.fn().mockImplementation(query => ({ matches: true, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn() })))
  const props = { applications: [application(0)], dashboard: emptyDashboard, overdueIds: new Set<string>(), loading: false, hasFilters: false, error: false }
  const wrapper = mount(ApplicationTable, { props, global })
  await wrapper.findAll('button').find(button => button.text() === 'Table')!.trigger('click')
  await flushPromises()
  expect(wrapper.find('table').exists()).toBe(true)
  expect(wrapper.find('.application-card').exists()).toBe(false)
  expect(wrapper.get('.at-scroll-viewport').attributes('aria-label')).toBe('Applications')
  expect(tablePreferences.mobileLayout).toBe('table')
  const reopened = mount(ApplicationTable, { props, global })
  expect(reopened.find('table').exists()).toBe(true)
  await reopened.findAll('button').find(button => button.text() === 'Cards')!.trigger('click')
  expect(reopened.get('.application-card .position').attributes('href')).toBe('#/applications/0')
})
