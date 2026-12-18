<script setup lang="ts">
import { t, messageText } from './i18n'

import { version as appVersion } from '../package.json'
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import Drawer from 'primevue/drawer'
import WorkspaceNavigation from './WorkspaceNavigation.vue'
import { workspaceRoute } from './navigation/workspaceRoutes'
import { provideBreadcrumbSection } from './navigation/breadcrumbs'
import { useMediaQuery } from './composables/useMediaQuery'
import { getApplication } from './api'
import ConfirmDialog from 'primevue/confirmdialog'
import Button from 'primevue/button'
import WorkspaceHeader from './components/shared/WorkspaceHeader.vue'
import { appearanceSaveError, setThemeMode, themeMode } from './settings/appearanceStore'
import { navigationSaveError, sidebarCollapsed, toggleSidebar } from './settings/navigationPreferences'
import { browserSession, workspaceLogin } from './auth'
import { trackActivity } from './session/activity'
import { request } from './api/client'
import { isAndroidWorkspace } from './android/nativeApi'
import { observeAndroidInvalidations } from './android/invalidations'
const props = withDefaults(defineProps<{ hosted?: boolean }>(), { hosted: false })
const emit = defineEmits<{ signout: []; openGuide: []; openLegal: [document: 'terms' | 'privacy'] }>()
const Applications = defineAsyncComponent(() => import('./Applications.vue'))
const AddApplication = defineAsyncComponent(() => import('./AddApplication.vue'))
const Interviews = defineAsyncComponent(() => import('./Interviews.vue'))
const Tasks = defineAsyncComponent(() => import('./Tasks.vue'))
const Dashboard = defineAsyncComponent(() => import('./Dashboard.vue'))
const FollowUps = defineAsyncComponent(() => import('./FollowUps.vue'))
const Documents = defineAsyncComponent(() => import('./Documents.vue'))
const AgentSettings = defineAsyncComponent(() => import('./AgentSettings.vue'))
const Exports = defineAsyncComponent(() => import('./Exports.vue'))

const hash = ref(window.location.hash || '#/dashboard')
const breadcrumbSection = provideBreadcrumbSection()
const companyHref = computed(() => {
  const id = hash.value.match(/^#\/(?:applications|followups)\/([^/?]+)/)?.[1]
  return id && id !== 'new' ? `#/applications/${id}` : undefined
})
watch(() => hash.value.split('?')[0], () => { breadcrumbSection.value = null })
const mailReviewId = computed(() => new URLSearchParams(hash.value.split('?')[1] ?? '').get('mailReview') || undefined)
const mainContent = ref<HTMLElement | null>(null)
const darkTheme = computed({ get: () => themeMode.value === 'dark', set: (dark: boolean) => setThemeMode(dark ? 'dark' : 'light') })
const currentRoute = computed(() => workspaceRoute(hash.value))
const page = computed(() => currentRoute.value.page)
const sectionTitle = computed(() => currentRoute.value.label)
let events: EventSource | null = null
let stopActivity: (() => void) | undefined
let stopAndroidInvalidations: (() => void) | undefined

const mobile = useMediaQuery('(max-width: 760px)')
const mobileMenuOpen = ref(false)
const company = ref('')
let companyRequest = 0
const sectionHref = computed(() => currentRoute.value.href)
async function loadBreadcrumb() {
  const version = ++companyRequest
  company.value = ''
  const match = hash.value.match(/^#\/(?:applications|followups)\/([^/]+)/)
  if (!match || match[1] === 'new') return
  try {
    const record = await getApplication(match[1]!)
    if (version === companyRequest) company.value = record.company
  } catch { /* The page displays its own loading error. */ }
}
watch(mobile, () => { mobileMenuOpen.value = false })
watch(hash, () => { mobileMenuOpen.value = false; void loadBreadcrumb() }, { immediate: true })
function toggleNavigation() { if (mobile.value) mobileMenuOpen.value = !mobileMenuOpen.value; else toggleSidebar() }
function route() { hash.value = window.location.hash || '#/dashboard' }
function breadcrumbInvalidated() { if (company.value) void loadBreadcrumb() }

onMounted(() => {
  stopActivity = trackActivity(() => request('/api/connections/google/activity', { method: 'POST' }))
  window.addEventListener('hashchange', route)
  window.addEventListener('tracker:invalidate', breadcrumbInvalidated)
  if (isAndroidWorkspace()) {
    stopAndroidInvalidations = observeAndroidInvalidations()
  } else {
    events = new EventSource('/api/events')
    events.addEventListener('auth.expired', () => browserSession.expire())
    events.onerror = () => { if (props.hosted) void workspaceLogin.check() }
    for (const topic of ['application.updated', 'application.created', 'interview.updated', 'task.updated', 'followup.updated', 'recipient.updated', 'document.updated', 'documents.updated', 'settings.updated']) {
      events.addEventListener(topic, (event) => window.dispatchEvent(new CustomEvent('tracker:invalidate', { detail: { topic, ...JSON.parse((event as MessageEvent).data) } })))
    }
  }
})
onUnmounted(() => { stopActivity?.(); stopAndroidInvalidations?.(); companyRequest++; window.removeEventListener('hashchange', route); window.removeEventListener('tracker:invalidate', breadcrumbInvalidated); events?.close() })
</script>

<template>
  <div class="shell" :class="{ 'sidebar-collapsed': sidebarCollapsed && !mobile }">
    <ConfirmDialog />
    <a class="skip-link" href="#main-content" @click.prevent="mainContent?.focus()">{{ t("Skip to content") }}</a>
    <Drawer v-if="mobile" v-model:visible="mobileMenuOpen" position="left" :header="t('My workspace')" :block-scroll="true" class="mobile-navigation" :style="{ width: 'min(320px, calc(100vw - 24px))', maxWidth: 'calc(100vw - 24px)' }" :pt="{ content: { style: 'padding: 0; display: flex; flex-direction: column; min-height: 0; overflow-y: auto; overscroll-behavior-y: contain; -webkit-overflow-scrolling: touch;' } }">
      <WorkspaceNavigation :page="page" @navigate="mobileMenuOpen = false" />
    </Drawer>
    <WorkspaceNavigation v-else :page="page" />
    <div class="workspace">
      <WorkspaceHeader
        v-model:dark="darkTheme"
        :mobile="mobile"
        :collapsed="mobile ? !mobileMenuOpen : sidebarCollapsed"
        :hosted="hosted"
        :title="sectionTitle"
        :href="sectionHref"
        :company="company"
        :company-href="companyHref"
        :section="breadcrumbSection?.label"
        @reset-section="breadcrumbSection?.reset()"
        @toggle-navigation="toggleNavigation"
        @signout="emit('signout')"
      />
      <p v-if="appearanceSaveError || navigationSaveError" class="preference-notice at-message warning" role="status">{{ messageText(String((appearanceSaveError || navigationSaveError) ?? '')) }}</p>
      <main ref="mainContent" id="main-content" tabindex="-1">
        <Dashboard v-if="page === 'dashboard'" />
        <AddApplication v-else-if="page === 'add-application'" :key="mailReviewId ?? 'new'" :mail-review-id="mailReviewId" />
        <Interviews v-else-if="page === 'interviews'" />
        <Tasks v-else-if="page === 'tasks'" />
        <FollowUps v-else-if="page === 'followups'" />
        <Documents v-else-if="page === 'documents'" />
        <Exports v-else-if="page === 'export'" />
        <AgentSettings v-else-if="page === 'settings'" />
        <Applications v-else />
      </main>
      <footer class="workspace-footer"><div>{{ t("Application Tracker") }} <span>{{ appVersion }}</span></div><nav :aria-label="t('Help and legal')"><Button type="button" text severity="secondary" @click="emit('openGuide')">{{ t("Welcome guide") }}</Button><Button type="button" text severity="secondary" @click="emit('openLegal', 'terms')">{{ t("Terms and conditions") }}</Button><Button type="button" text severity="secondary" @click="emit('openLegal', 'privacy')">{{ t("Privacy & cookies") }}</Button></nav></footer>
    </div>
  </div>
</template>
