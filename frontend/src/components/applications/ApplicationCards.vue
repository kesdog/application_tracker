<script setup lang="ts">
import { computed } from 'vue'
import Paginator from 'primevue/paginator'
import type { Application, DashboardData } from '../../api'
import { t, messageText } from '../../i18n'
import { contractLabel, positionLabel, remotePolicyMeta, sourceLabel } from '../../presentation/applicationPresentation'
import { nextApplicationAction } from '../../presentation/nextAction'
import { followupTargetStatus } from '../../presentation/followupTargets'
import { tablePreferences } from '../../settings/tablePreferences'
import ApplicationStatusTag from './ApplicationStatusTag.vue'
import ApplicationOutcomeTag from './ApplicationOutcomeTag.vue'
import ApplicationNextAction from './ApplicationNextAction.vue'
import CompletedFollowUps from './CompletedFollowUps.vue'
import FollowUpTarget from '../followups/FollowUpTarget.vue'
import EmailReference from '../../EmailReference.vue'

const props = defineProps<{ applications: Application[]; dashboard: DashboardData | null; overdueIds: Set<string>; sortField: keyof Application; sortOrder: number }>()
const first = defineModel<number>('first', { required: true })
const columns = computed(() => new Set(tablePreferences.columns))
const records = computed(() => [...props.applications]
  .sort((a, b) => String(a[props.sortField] ?? '').localeCompare(String(b[props.sortField] ?? '')) * props.sortOrder)
  .slice(first.value, first.value + tablePreferences.pageSize))
</script>

<template>
  <div class="application-cards">
    <ul class="application-card-list" :aria-label="t('Applications')">
      <li v-for="record in records" :key="record.id" class="application-card" :class="{ 'card-overdue': overdueIds.has(record.id) }">
        <div class="card-heading"><strong>{{ record.company }}</strong><time :datetime="record.date_applied" :aria-label="`${t('Date applied')}: ${record.date_applied}`">{{ record.date_applied }}</time></div>
        <a class="position" :href="`#/applications/${record.id}`">{{ positionLabel(record.job_title) }}</a>
        <p v-if="record.intermediary" class="card-secondary">{{ t('Via') }} {{ record.intermediary }}</p>
        <div class="card-status"><ApplicationStatusTag :status="record.status" /><FollowUpTarget :status="followupTargetStatus(record)" /><CompletedFollowUps :count="record.completed_followup_count" /><ApplicationOutcomeTag v-if="columns.has('outcome') && record.outcome" :outcome="record.outcome" /></div>
        <p v-if="(columns.has('location') && (record.location || record.remote_policy)) || (columns.has('contract') && record.contract_type)" class="card-secondary"><template v-if="columns.has('location')"><span v-if="record.location">{{ record.location }}</span><span v-if="record.remote_policy">{{ messageText(remotePolicyMeta[record.remote_policy]?.label ?? record.remote_policy) }}</span></template><span v-if="columns.has('contract') && record.contract_type">{{ messageText(contractLabel(record.contract_type)) }}</span></p>
        <ApplicationNextAction v-if="columns.has('nextAction') && nextApplicationAction(record.id, dashboard)" :action="nextApplicationAction(record.id, dashboard)" />
        <p v-else-if="overdueIds.has(record.id)" class="card-secondary">{{ t('Overdue follow-up') }}</p>
        <div v-if="record.email_reference || columns.has('source')" class="card-links"><EmailReference v-if="record.email_reference" :reference="record.email_reference" primary :context="t('{p0} at {p1}', { p0: record.job_title, p1: record.company })" /><template v-if="columns.has('source')"><span>{{ sourceLabel(record.source) }}</span><a v-if="record.job_url" :href="record.job_url" target="_blank" rel="noopener noreferrer">{{ t('Posting') }}</a></template></div>
      </li>
    </ul>
    <Paginator v-model:first="first" :rows="tablePreferences.pageSize" :total-records="applications.length" template="PrevPageLink CurrentPageReport NextPageLink" :current-page-report-template="t('{first}–{last} of {totalRecords}')" />
  </div>
</template>

<style scoped>
.application-card-list { list-style:none; padding:0; margin:0; }
.application-card { padding:20px; border-bottom:1px solid var(--at-border); display:grid; gap:12px; min-width:0; overflow-wrap:anywhere; }
.application-card:last-child { border-bottom:0; }
.card-heading { display:flex; justify-content:space-between; align-items:baseline; gap:16px; }
.card-heading strong { font-size:16px; line-height:1.45; }
.card-heading time { flex-shrink:0; font-size:13px; color:var(--at-text-muted); font-variant-numeric:tabular-nums; }
.position { font-size:16px; line-height:1.6; font-weight:600; width:fit-content; }
.card-status, .card-links { display:flex; gap:8px 14px; flex-wrap:wrap; align-items:center; }
.card-secondary { margin:0; display:flex; flex-wrap:wrap; gap:8px 16px; color:var(--at-text-muted); font-size:14px; }
.card-links { font-size:14px; }
.card-links a { min-height:32px; display:inline-flex; align-items:center; }
.card-overdue { box-shadow:inset 3px 0 var(--at-overdue); }
@media (max-width:380px) { .application-card { padding:16px; }.card-heading { flex-wrap:wrap; gap:4px; } }
</style>
