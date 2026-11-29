<script setup lang="ts">
import { t, messageText, errorText } from './i18n'

import { computed, onMounted, onUnmounted, reactive, ref, useId } from 'vue'
import Button from 'primevue/button'
import ActiveApplicationFilters from './components/applications/ActiveApplicationFilters.vue'
import { getDashboard, listApplications, type Application, type ApplicationFilters, type DashboardData } from './api'
import ApplicationFocus from './ApplicationFocus.vue'
import ApplicationTable from './components/applications/ApplicationTable.vue'
import ApplicationSyncControl from './components/applications/ApplicationSyncControl.vue'
import TablePreferences from './components/settings/TablePreferences.vue'
import ApplicationFilterForm from './ApplicationFilters.vue'
import { activeFilterLabels, appliedFilters, blankFilters } from './applicationFilters'

function selectedId() {
  const match = window.location.hash.match(/^#\/applications\/([^/]+)$/)
  return match ? match[1]! : null
}
const focusedId = ref(selectedId())
function navigate() { focusedId.value = selectedId(); if (!focusedId.value) void refresh() }
const applications = ref<Application[]>([])
const dashboard = ref<DashboardData | null>(null)
const loading = ref(false)
const loadError = ref('')
const filters = reactive<ApplicationFilters>({ ...appliedFilters })
const filterPanelId = useId()
const filtersOpen = ref(false)
const overdueIds = computed(() => new Set(dashboard.value?.overdue_followups.map(item => item.application.id) ?? []))
const activeFilters = computed(() => activeFilterLabels(appliedFilters))
const hasFilters = computed(() => activeFilters.value.length > 0)
let requestVersion = 0

async function refresh(requestedFilters: ApplicationFilters = { ...appliedFilters }) {
  const version = ++requestVersion
  loading.value = true
  loadError.value = ''
  try {
    const [records, summary] = await Promise.all([listApplications(requestedFilters), getDashboard()])
    if (version !== requestVersion) return
    applications.value = records
    dashboard.value = summary
    Object.assign(appliedFilters, blankFilters(), requestedFilters)
  } catch {
    if (version === requestVersion) loadError.value = t("Unable to load applications. Check that the backend is running, then refresh the list.")
  } finally { if (version === requestVersion) loading.value = false }
}
function applyFilters() { void refresh({ ...filters }) }
function clearFilters() { Object.assign(filters, blankFilters()); void refresh(blankFilters()) }
function removeFilter(key: keyof ApplicationFilters) {
  filters[key] = ''
  void refresh({ ...appliedFilters, [key]: '' })
}
function onInvalidation() { if (!focusedId.value) void refresh() }
onMounted(() => {
  window.addEventListener('hashchange', navigate)
  window.addEventListener('tracker:invalidate', onInvalidation)
  if (!focusedId.value) void refresh()
})
onUnmounted(() => {
  requestVersion++
  window.removeEventListener('hashchange', navigate)
  window.removeEventListener('tracker:invalidate', onInvalidation)
})
</script>

<template>
  <ApplicationFocus v-if="focusedId" :key="focusedId" :id="focusedId" />
  <section v-else aria-labelledby="applications-title">
    <div class="page-heading"><div><h2 id="applications-title" class="sr-only">{{ t("All applications") }}</h2></div><Button as="a" href="#/applications/new" :label="t('Add application')" icon="pi pi-plus" /></div>
    <div class="list-heading">
      <div class="list-tools">
        <span class="record-count" aria-live="polite">{{ hasFilters ? t('{p0} matching applications', { p0: applications.length }) : t('{p0} applications', { p0: applications.length }) }}</span>
        <Button type="button" class="mobile-icon-button" severity="secondary" outlined icon="pi pi-filter" :label="t('Filters')" :aria-label="t('Filters')" :title="t('Filters')" :aria-expanded="filtersOpen" :aria-controls="filterPanelId" @click="filtersOpen = !filtersOpen" />
        <TablePreferences />
      </div>
      <ApplicationSyncControl @changed="refresh()" />
    </div>
    <ApplicationFilterForm v-show="filtersOpen" :id="filterPanelId" embedded :filters="filters" :loading="loading" @apply="applyFilters" @clear="clearFilters" />
    <ActiveApplicationFilters :filters="appliedFilters" :loading="loading" @remove="removeFilter" @clear="clearFilters" />
    <p v-if="loadError" class="at-message error" role="alert">{{ errorText(loadError) }}</p>
    <ApplicationTable :applications="applications" :dashboard="dashboard" :overdue-ids="overdueIds" :loading="loading" :has-filters="hasFilters" :error="Boolean(loadError)" />
  </section>
</template>
<style scoped>
.list-heading { display:flex; align-items:flex-start; justify-content:space-between; gap:12px 16px; flex-wrap:wrap; margin:16px 0 12px; }
.list-tools { display:flex; flex-wrap:wrap; align-items:flex-start; gap:8px; min-width:0; }
.record-count { display:flex; align-items:center; min-height:44px; padding-inline-end:4px; font-size:14px; color:var(--at-text-muted); }
.list-tools > button { min-height:44px; }
.list-tools > :deep(.table-preferences) { margin:0; }
.list-tools :deep(.table-preferences > summary) { min-height:44px; padding:12px 14px; }
@media (max-width:760px) {
  .list-heading { display:grid; grid-template-columns:44px 46px minmax(44px,1fr); gap:12px 8px; }
  .list-tools, .list-heading :deep(.application-sync) { display:contents; }
  .record-count { grid-column:1 / -1; min-height:auto; }
  .list-heading :deep(.application-sync > :not(.mobile-icon-button)), .list-heading :deep(.table-preferences[open]) { grid-column:1 / -1; }
  .list-heading :deep(.mobile-icon-button) { justify-self:start; }
}
@media (max-width:520px) {
  .record-count { flex-basis:100%; min-height:auto; }
}
</style>
