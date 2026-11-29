<script setup lang="ts">
import { t, messageText, errorText } from '../../i18n'

import { computed, ref, watch } from 'vue'
import DataTable, { type DataTablePassThroughMethodOptions, type DataTableSortEvent } from 'primevue/datatable'
import Column from 'primevue/column'
import Button from 'primevue/button'
import ScrollRegion from '../shared/ScrollRegion.vue'
import ApplicationCards from './ApplicationCards.vue'
import { useMediaQuery } from '../../composables/useMediaQuery'
import type { Application, DashboardData } from '../../api'
import { applicationRowClass, contractLabel, positionLabel, remotePolicyMeta, sourceLabel } from '../../presentation/applicationPresentation'
import { nextApplicationAction } from '../../presentation/nextAction'
import { tablePreferences, updateTablePreferences } from '../../settings/tablePreferences'
import AppTag from '../shared/AppTag.vue'
import CompletedFollowUps from './CompletedFollowUps.vue'
import ApplicationStatusTag from './ApplicationStatusTag.vue'
import ApplicationOutcomeTag from './ApplicationOutcomeTag.vue'
import ApplicationNextAction from './ApplicationNextAction.vue'
import EmailReference from '../../EmailReference.vue'
import FollowUpTarget from '../followups/FollowUpTarget.vue'
import { followupTargetStatus } from '../../presentation/followupTargets'

const props = defineProps<{ applications: Application[]; dashboard: DashboardData | null; overdueIds: Set<string>; loading: boolean; hasFilters: boolean; error: boolean }>()
const first = ref(0)
const sortField = ref<keyof Application>('date_applied')
const sortOrder = ref(-1)
const mobile = useMediaQuery('(max-width: 760px)')
const showCards = computed(() => mobile.value && tablePreferences.mobileLayout === 'cards')
const columns = computed(() => new Set(tablePreferences.columns))
watch(() => props.applications, () => { first.value = 0 })
watch(() => tablePreferences.pageSize, () => { first.value = 0 })
function sorted(event: DataTableSortEvent) {
  if (typeof event.sortField === 'string') sortField.value = event.sortField as keyof Application
  sortOrder.value = event.sortOrder ?? -1
}
function openRow(event: { originalEvent: Event; data: Application }) {
  if ((event.originalEvent.target as Element)?.closest("a, button, input, select, textarea")) return
  const mouse = event.originalEvent as MouseEvent
  if (mouse.ctrlKey || mouse.metaKey || mouse.shiftKey || mouse.altKey) return
  window.location.hash = `#/applications/${event.data.id}`
}
function rowAttributes({ instance }: DataTablePassThroughMethodOptions) {
  const row = instance.rowData as Application
  if (!row) return {}
  return { tabindex: 0, 'aria-label': t("Open application for {p0} at {p1}", { p0: row.job_title, p1: row.company }), onKeydown: (event: KeyboardEvent) => rowKeyboard(event, row) }
}
function rowKeyboard(event: KeyboardEvent, row: Application) {
  if (event.target !== event.currentTarget || !["Enter", ' '].includes(event.key)) return
  event.preventDefault()
  window.location.hash = `#/applications/${row.id}`
}
</script>
<template>
  <div class="table-panel at-striped-table" :aria-busy="loading" :class="`density-${tablePreferences.density}`">
  <div v-if="mobile" class="mobile-layout" role="group" :aria-label="t('Application layout')">
    <Button type="button" severity="secondary" :outlined="!showCards" :aria-pressed="showCards" icon="pi pi-th-large" :label="t('Cards')" @click="updateTablePreferences({ mobileLayout: 'cards' })" />
    <Button type="button" severity="secondary" :outlined="showCards" :aria-pressed="!showCards" icon="pi pi-table" :label="t('Table')" @click="updateTablePreferences({ mobileLayout: 'table' })" />
  </div>
    <ApplicationCards v-if="showCards && applications.length" v-model:first="first" :applications="applications" :dashboard="dashboard" :overdue-ids="overdueIds" :sort-field="sortField" :sort-order="sortOrder" />
    <p v-else-if="showCards" class="empty" role="status">{{ loading ? t("Loading applications…") : error ? t("Applications could not be loaded. Try refreshing the list.") : hasFilters ? t("No applications match these filters.") : t("No applications yet. Add your first submitted application to get started.") }}</p>
    <ScrollRegion v-else :label="t('Applications')" target="[data-pc-section='tablecontainer']">
    <DataTable v-model:first="first" :value="applications" data-key="id" :pt="{ bodyRow: rowAttributes }" @row-click="openRow" paginator :rows="tablePreferences.pageSize" :rows-per-page-options="[10, 20, 50, 100]" :loading="loading" :sort-field="sortField" :sort-order="sortOrder" @sort="sorted" :row-class="(row: Application) => applicationRowClass(row, overdueIds)" paginator-template="PrevPageLink PageLinks NextPageLink RowsPerPageDropdown CurrentPageReport" :current-page-report-template="t('{first}–{last} of {totalRecords}')" :table-props="{ 'aria-label': t('Applications') }" :table-style="{ minWidth: '48rem' }" @update:rows="updateTablePreferences({ pageSize: $event })">
      <template #empty><p class="empty" :role="loading ? 'status' : undefined">{{ errorText(String((loading ? t("Loading applications…") : error ? t("Applications could not be loaded. Try refreshing the list.") : hasFilters ? t("No applications match these filters.") : t("No applications yet. Add your first submitted application to get started.")) ?? '')) }}</p></template>
      <Column field="date_applied" :header="t('Date applied')" sortable><template #body="{ data }"><span class="date-cell">{{ data.date_applied }}</span></template></Column>
      <Column field="company" :header="t('Company')" sortable><template #body="{ data }"><strong class="company">{{ data.company }}</strong><small v-if="data.intermediary" class="secondary">{{ t("Via") }} {{ data.intermediary }}</small></template></Column>
      <Column field="job_title" :header="t('Position')" sortable><template #body="{ data }"><a class="position" :href="`#/applications/${data.id}`">{{ positionLabel(data.job_title) }}</a><EmailReference v-if="data.email_reference" class="application-email" :reference="data.email_reference" primary :context="t('{p0} at {p1}', { p0: data.job_title, p1: data.company })" /><span v-if="overdueIds.has(data.id) && !columns.has('nextAction')" class="secondary">{{ t("Overdue follow-up") }}</span></template></Column>
      <Column v-if="columns.has('location')" field="location" :header="t('Location')" sortable><template #body="{ data }">{{ data.location || '—' }}<small v-if="data.remote_policy" class="secondary">{{ messageText(String((remotePolicyMeta[data.remote_policy]?.label ?? data.remote_policy) ?? '')) }}</small></template></Column>
      <Column v-if="columns.has('contract')" :header="t('Contract')"><template #body="{ data }"><AppTag v-if="data.contract_type" :label="messageText(String((contractLabel(data.contract_type)) ?? ''))" /><span v-else>—</span></template></Column>
      <Column field="status" :header="t('Status')" sortable><template #body="{ data }"><div class="status-cell"><ApplicationStatusTag :status="data.status" /><FollowUpTarget :status="followupTargetStatus(data)" /><CompletedFollowUps :count="data.completed_followup_count" /></div></template></Column>
      <Column v-if="columns.has('outcome')" :header="t('Outcome')"><template #body="{ data }"><ApplicationOutcomeTag :outcome="data.outcome" /></template></Column>
      <Column v-if="columns.has('nextAction')" :header="t('Next action')"><template #body="{ data }"><ApplicationNextAction :action="nextApplicationAction(data.id, dashboard)" /></template></Column>
      <Column v-if="columns.has('source')" :header="t('Source')"><template #body="{ data }"><div class="source-cell"><span>{{ sourceLabel(data.source) }}</span><a v-if="data.job_url" :href="data.job_url" target="_blank" rel="noopener noreferrer" :aria-label="t('Open posting for {p0} at {p1}', { p0: data.job_title, p1: data.company })">{{ t("Posting") }} <i class="pi pi-external-link" aria-hidden="true" /></a></div></template></Column>
    </DataTable>
    </ScrollRegion>
  </div>
</template>
<style scoped>
.mobile-layout { display:flex; flex-wrap:wrap; gap:12px; padding:16px; border-bottom:1px solid var(--at-border); }
.mobile-layout > :deep(button) { flex:1; }
.table-panel { background:var(--at-surface); border:1px solid var(--at-border); border-radius:12px; overflow:hidden; }
:deep(.p-datatable-table-container) { overflow-x:auto; }
:deep(.p-datatable-thead > tr > th) { white-space:nowrap; font-size:13px; font-weight:650; background:var(--at-surface-muted); }
:deep(.p-datatable-tbody > tr > td) { vertical-align:top; font-size:15px; line-height:1.6; min-width:128px; max-width:380px; overflow-wrap:break-word; }
:deep(.p-datatable-thead > tr > th + th), :deep(.p-datatable-tbody > tr > td + td) { border-left:1px solid color-mix(in srgb, var(--at-border) 65%, transparent); }
:deep(.p-datatable-tbody > tr > td:nth-child(2)) { min-width:170px; }
:deep(.p-datatable-tbody > tr > td:nth-child(3)) { min-width:250px; }
.density-compact :deep(.p-datatable-tbody > tr > td), .density-compact :deep(.p-datatable-thead > tr > th) { padding:16px 20px; }
.density-comfortable :deep(.p-datatable-tbody > tr > td), .density-comfortable :deep(.p-datatable-thead > tr > th) { padding:22px 24px; }
:deep(.row-overdue > td:first-child) { box-shadow:inset 3px 0 var(--at-overdue); }
:deep(.row-closed > td:first-child) { box-shadow:inset 3px 0 var(--at-posting-closed); }
:deep(.p-datatable-tbody > tr[data-p-index]) { cursor:pointer; }
:deep(.p-datatable-tbody > tr[data-p-index]:hover) { background:var(--at-surface-muted); }
:deep(.p-datatable-tbody > tr:focus-visible) { outline:3px solid var(--at-focus); outline-offset:-3px; }
.company { font-weight:650; }
.secondary { display:block; color:var(--at-text-muted); margin-top:6px; font-size:13px; line-height:1.5; }
.date-cell { white-space:nowrap; font-size:14px; font-variant-numeric:tabular-nums; }
.position { font-weight:600; text-decoration-thickness:1px; }
.application-email { display:flex; margin-top:8px; }
.source-cell :deep(a) { display:block; margin-top:8px; font-size:14px; }
.source-cell i { font-size:12px; }
.status-cell { display:flex; align-items:flex-start; flex-direction:column; gap:8px; }
.empty { padding:28px 20px; margin:0; color:var(--at-text-muted); line-height:1.7; }
</style>
