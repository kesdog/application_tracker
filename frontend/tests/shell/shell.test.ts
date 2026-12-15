// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import App from '../../src/App.vue'
import Drawer from 'primevue/drawer'
import * as api from '../../src/api'
import AppearanceSettings from '../../src/components/settings/AppearanceSettings.vue'
import { loadAppearance, themeMode } from '../../src/settings/appearanceStore'
import { navigationSaveError, sidebarCollapsed, sidebarStorageKey } from '../../src/settings/navigationPreferences'

vi.mock('../../src/Dashboard.vue', async () => ({ __esModule: true, default: {
  components: { PageTabs: (await import('../../src/components/shared/PageTabs.vue')).default },
  template: `<PageTabs label="Dashboard views" :tabs="[{value:'activity',label:'Activity'},{value:'upcoming',label:'Upcoming'}]"><template #activity>Dashboard content</template><template #upcoming>Upcoming content</template></PageTabs>`,
} }))
vi.mock('../../src/Applications.vue', async () => ({ __esModule: true, default: {
  components: { PageTabs: (await import('../../src/components/shared/PageTabs.vue')).default },
  template: `<PageTabs label="Application sections" :tabs="[{value:'overview',label:'Overview'},{value:'documents',label:'Documents'}]"><template #overview>Application content</template><template #documents>Documents content</template></PageTabs>`,
} }))
vi.mock('../../src/api', async original => ({ ...await original<typeof import('../../src/api')>(), getApplication: vi.fn() }))
enableAutoUnmount(afterEach)
beforeEach(() => {
  localStorage.clear(); loadAppearance(); sidebarCollapsed.value = false; navigationSaveError.value = ''
  window.location.hash = '#/dashboard'
  vi.stubGlobal('EventSource', class { addEventListener() {} close() {} })
  vi.stubGlobal('matchMedia', vi.fn().mockImplementation(query => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} })))
})
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); loadAppearance(); sidebarCollapsed.value = false })
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]], stubs: { ConfirmDialog: true } }

it('collapses to an accessible icon rail, persists the choice and expands again', async () => {
  const wrapper = mount(App, { global })
  await flushPromises()
  await wrapper.get('button[aria-label="Collapse sidebar"]').trigger('click')
  expect(wrapper.get('.shell').classes()).toContain('sidebar-collapsed')
  expect(wrapper.get('button[aria-label="Expand sidebar"]').attributes('aria-expanded')).toBe('false')
  expect(wrapper.get('button[aria-label="Expand sidebar"]').attributes('aria-controls')).toBe('workspace-sidebar')
  expect(JSON.parse(localStorage.getItem(sidebarStorageKey)!)).toBe(true)
  expect(wrapper.find('.primary-nav a[href="#/applications/new"]').exists()).toBe(false)
  for (const name of ['Dashboard', 'All applications', 'Interviews', 'Tasks', 'Export', 'Settings']) {
    const link = wrapper.get(`a[aria-label="${name}"]`)
    expect(link.attributes('title')).toBe(name)
    expect(link.attributes('href')).toMatch(/^#\//)
  }
  await wrapper.get('button[aria-label="Expand sidebar"]').trigger('click')
  expect(wrapper.get('.shell').classes()).not.toContain('sidebar-collapsed')
})

it('uses a closed left drawer on mobile and closes it after navigation', async () => {
  vi.stubGlobal('matchMedia', vi.fn().mockImplementation(query => ({ matches: query === '(max-width: 760px)', media: query, addEventListener() {}, removeEventListener() {} })))
  const wrapper = mount(App, { global, attachTo: document.body })
  await flushPromises()
  expect(document.querySelector('#workspace-sidebar')).toBeNull()
  expect(wrapper.find('#workspace-theme').exists()).toBe(false)
  await wrapper.get('button[aria-label="Open navigation"]').trigger('click')
  await flushPromises()
  expect(wrapper.get('button[aria-label="Close navigation"]').attributes('aria-expanded')).toBe('true')
  expect(wrapper.getComponent(Drawer).props('position')).toBe('left')
  expect(wrapper.getComponent(Drawer).props('blockScroll')).toBe(true)
  expect(document.querySelector('#workspace-sidebar a[aria-label="All applications"] .pi-briefcase')).not.toBeNull()
  ;(document.querySelector('#workspace-sidebar a[aria-label="All applications"]') as HTMLElement).click()
  await flushPromises()
  expect(wrapper.get('button[aria-label="Open navigation"]').attributes('aria-expanded')).toBe('false')
})

it('changes the theme from appearance settings and restores each saved palette', async () => {
  const wrapper = mount(AppearanceSettings, { global })
  await wrapper.get('input[name="settings-theme"][value="dark"]').setValue()
  expect(themeMode.value).toBe('dark')
  await wrapper.get('input[name="settings-theme"][value="light"]').setValue()
  expect(themeMode.value).toBe('light')
})

it('includes the current company in breadcrumbs and clears it on other pages', async () => {
  window.location.hash = '#/applications/job-1'
  vi.mocked(api.getApplication).mockResolvedValue({ company: 'Example Ltd' } as api.Application)
  const wrapper = mount(App, { global })
  await flushPromises()
  expect(wrapper.get('nav[aria-label="Breadcrumb"]').text()).toContain('Example Ltd')
  await vi.waitFor(() => expect(wrapper.find('.current-section').exists()).toBe(true))
  expect(wrapper.get('.current-company').attributes('href')).toBe('#/applications/job-1')
  expect(wrapper.get('.current-company').attributes('aria-current')).toBeUndefined()
  expect(wrapper.get('.current-section').text()).toBe('Overview')
  await wrapper.findAll('[role=tab]').find(tab => tab.text() === 'Documents')!.trigger('click')
  expect(wrapper.get('.current-section').text()).toBe('Documents')
  expect(wrapper.get('.current-section').attributes('aria-current')).toBe('page')
  window.location.hash = '#/dashboard'
  window.dispatchEvent(new Event('hashchange'))
  await flushPromises()
  expect(wrapper.find('.current-company').exists()).toBe(false)
  expect(wrapper.get('.current-section').text()).toBe('Activity')
  expect(wrapper.findAll('.primary-nav a[href="#/applications"]')).toHaveLength(1)
})

it('tracks tab changes and resets the section when its parent breadcrumb is clicked', async () => {
  const wrapper = mount(App, { global })
  await flushPromises()
  await vi.waitFor(() => expect(wrapper.findAll('[role=tab]')).toHaveLength(2))
  await wrapper.findAll('[role=tab]').find(tab => tab.text() === 'Upcoming')!.trigger('click')
  const trail = wrapper.get('nav[aria-label="Breadcrumb"]')
  expect(trail.text()).toContain('Upcoming')
  expect(trail.findAll('[aria-current="page"]')).toHaveLength(1)
  trail.get('a[href="#/dashboard"]').element.addEventListener('click', event => event.preventDefault(), { once: true })
  await trail.get('a[href="#/dashboard"]').trigger('click')
  expect(wrapper.get('.current-section').text()).toBe('Activity')
})

it('keeps the active section and company in the mobile breadcrumb markup', async () => {
  vi.stubGlobal('matchMedia', vi.fn().mockImplementation(query => ({ matches: query === '(max-width: 760px)', media: query, addEventListener() {}, removeEventListener() {} })))
  window.location.hash = '#/applications/job-1'
  vi.mocked(api.getApplication).mockResolvedValue({ company: 'Example Ltd' } as api.Application)
  const wrapper = mount(App, { global })
  await flushPromises()
  await vi.waitFor(() => expect(wrapper.findAll('[role=tab]').map(tab => tab.text())).toContain('Documents'))
  await wrapper.findAll('[role=tab]').find(tab => tab.text() === 'Documents')!.trigger('click')
  const trail = wrapper.get('nav[aria-label="Breadcrumb"]')
  expect(trail.text()).toContain('Example Ltd')
  expect(trail.text()).toContain('Documents')
})

it('toggles both directions through the labeled switch and keeps the current route', async () => {
  const wrapper = mount(App, { global })
  await flushPromises()
  await wrapper.get('input#workspace-theme').setValue(true)
  expect(themeMode.value).toBe('dark')
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(wrapper.text()).toContain('Dark · Midnight')
  expect(window.location.hash).toBe('#/dashboard')
  await wrapper.get('input#workspace-theme').setValue(false)
  expect(themeMode.value).toBe('light')
  expect(wrapper.text()).toContain('Light · Paper')
})

it('offers the welcome guide and legal documents from the footer', async () => {
  const wrapper = mount(App, { global })
  await flushPromises()
  const help = wrapper.get('nav[aria-label="Help and legal"]')
  const buttons = help.findAll('button')
  for (const button of buttons) await button.trigger('click')
  expect(wrapper.emitted('openGuide')).toEqual([[]])
  expect(wrapper.emitted('openLegal')).toEqual([['terms'], ['privacy']])
})
