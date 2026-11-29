<script setup lang="ts">
import { t, messageText, errorText } from './i18n'

import PageTabs from './components/shared/PageTabs.vue'
import Button from 'primevue/button'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { getDashboard, type DashboardData } from './api'
import { dateTimeText } from './dateText'
import Pagination from './Pagination.vue'
import ScrollRegion from './components/shared/ScrollRegion.vue'
import { urgencyMeta } from './presentation/taskPresentation'
import { actorLabels } from './presentation/timelinePresentation'

const dashboard = ref<DashboardData | null>(null)
const loading = ref(false)
const error = ref('')
const followupPage = ref(1)
const followupPageSize = 10
const cards = computed(() => dashboard.value ? [
  { get label() { return t("Active applications") }, value: dashboard.value.counts.active_applications, tone: 'neutral' },
  { get label() { return t("Tasks needing attention") }, value: dashboard.value.counts.tasks_due + dashboard.value.counts.tasks_overdue, tone: dashboard.value.counts.tasks_overdue ? 'urgent' : 'neutral' },
  { get label() { return t("Follow-ups needing attention") }, value: dashboard.value.counts.followups_due + dashboard.value.counts.followups_overdue, tone: dashboard.value.counts.followups_overdue ? 'urgent' : 'neutral' },
  { get label() { return t("Upcoming interviews") }, value: dashboard.value.counts.upcoming_interviews, tone: 'interview' },
] : [])
const followups = computed(() => dashboard.value
  ? [...dashboard.value.overdue_followups, ...dashboard.value.due_followups].sort((a, b) => a.due_at.localeCompare(b.due_at))
  : [])
const visibleFollowups = computed(() => followups.value.slice((followupPage.value - 1) * followupPageSize, followupPage.value * followupPageSize))
const workPage = ref(1)
const upcomingWork = computed(() => dashboard.value?.upcoming.filter(item => item.kind !== 'FOLLOWUP') ?? [])
const visibleWork = computed(() => upcomingWork.value.slice((workPage.value - 1) * 10, workPage.value * 10))

const urgency = (dueAt: string) => urgencyMeta(dueAt).tone

async function load() {
  loading.value = true; error.value = ''
  try { dashboard.value = await getDashboard(); followupPage.value = 1; workPage.value = 1 }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t("Unable to load dashboard.") }
  finally { loading.value = false }
}

const onInvalidation = () => { void load() }
onMounted(() => { void load(); window.addEventListener('tracker:invalidate', onInvalidation) })
onUnmounted(() => window.removeEventListener('tracker:invalidate', onInvalidation))
</script>

<template>
  <section aria-labelledby="dashboard-title">
    <div class="page-heading"><div><h2 id="dashboard-title" class="sr-only">{{ t("Dashboard") }}</h2></div><Button type="button" class="mobile-icon-button" :icon="loading ? 'pi pi-spinner pi-spin' : 'pi pi-refresh'" :label="loading ? t('Loading…') : t('Refresh')" :aria-label="loading ? t('Loading…') : t('Refresh')" :title="t('Refresh')" :disabled="loading" @click="load" /></div>
    <p v-if="error" class="at-message error" role="alert">{{ errorText(String((error) ?? '')) }}</p>
    <p v-if="loading && !dashboard" role="status">{{ t("Loading dashboard…") }}</p>
    <template v-if="dashboard">
      <div class="metrics"><article v-for="card in cards" :key="card.label" class="metric" :class="card.tone"><strong>{{ card.value }}</strong><span>{{ messageText(String((card.label) ?? '')) }}</span></article></div>
      <PageTabs :label="t('Dashboard views')" :tabs="[{ value: 'activity', get label() { return t('Activity') }, icon: 'pi-history' }, { value: 'upcoming', get label() { return t('Upcoming') }, icon: 'pi-calendar' }, { value: 'followups', get label() { return t('Follow-ups') }, icon: 'pi-envelope', count: followups.length }]">
      <template #upcoming><section class="panel"><div class="section-heading"><h3>{{ t("Upcoming work & deadlines") }}</h3><span>{{ t('Overdue and next {p0} days', { p0: 7 }) }}</span></div><p v-if="!upcomingWork.length" class="empty">{{ t("No tasks, interviews or deadlines in the next seven days.") }}</p><ul v-else class="items"><li v-for="item in visibleWork" :key="`${item.kind}-${item.id}`"><strong>{{ item.kind === 'TASK' ? item.title : messageText(item.title) }}</strong><p><a :href="`#/applications/${item.application.id}`">{{ item.application.company }} · {{ item.application.job_title }}</a></p><small>{{ item.kind === 'DEADLINE' ? item.due_at.slice(0, 10) : dateTimeText(item.due_at) }}</small></li></ul><Pagination v-model:page="workPage" :total="upcomingWork.length" :page-size="10" :label="t('upcoming work')" /></section>
      </template><template #followups><section class="panel followups-panel"><div class="section-heading"><h3>{{ t("Follow-ups") }}</h3><a href="#/followups">{{ t("View all follow-ups") }}</a></div><p v-if="!followups.length" class="empty">{{ t("No follow-ups are due in the next seven days.") }}</p><ScrollRegion v-else :label="t('Follow-ups')"><table class="at-striped-table"><thead><tr><th>{{ t("Due") }}</th><th>{{ t("Application") }}</th><th>{{ t("Company") }}</th><th>{{ t("Status") }}</th></tr></thead><tbody><tr v-for="item in visibleFollowups" :key="item.id" :class="`urgency-${urgency(item.due_at)}`"><td><time :datetime="item.due_at">{{ dateTimeText(item.due_at) }}</time></td><td><a :href="`#/followups/${item.application.id}/${item.id}`">{{ item.application.job_title }}</a></td><td>{{ item.application.company }}</td><td><span class="urgency-badge" :class="urgency(item.due_at)">{{ urgencyMeta(item.due_at).label }}</span></td></tr></tbody></table></ScrollRegion><Pagination v-model:page="followupPage" :total="followups.length" :page-size="followupPageSize" :label="t('follow-ups')" /></section>
      </template><template #activity><section class="panel recent-panel"><div class="section-heading"><h3>{{ t("Recent activity") }}</h3><span>{{ dashboard.recent_activity.length }}</span></div><p v-if="!dashboard.recent_activity.length" class="empty">{{ t("No recent activity.") }}</p><ol v-else class="items activity"><li v-for="event in dashboard.recent_activity" :key="event.id"><div><strong>{{ event.event_type === 'MANUAL' ? event.summary : messageText(event.summary) }}</strong><p><a :href="`#/applications/${event.application.id}`">{{ event.application.job_title }}</a> · {{ event.application.company }}</p><small>{{ dateTimeText(event.created_at) }}<template v-if="actorLabels[event.actor_type]"> · {{ t(actorLabels[event.actor_type]) }}</template></small></div></li></ol></section>
      </template></PageTabs>
    </template>
  </section>
</template>

<style scoped>
@layer legacy {
.page-heading, .section-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; }.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 20px; }.metric { display: flex; flex-direction: column; gap: 3px; background: var(--at-surface); border: 1px solid var(--at-border); border-radius: 8px; padding: 14px; }.metric strong { font-size: 23px; color: var(--at-primary); }.metric span, .section-heading span { color: var(--at-text-muted); font-size: 12px; }.metric.urgent { border-top: 3px solid var(--at-overdue); }.metric.urgent strong { color: var(--at-overdue); }.metric.interview { border-top: 3px solid var(--at-interview); }.panel { background: var(--at-surface); border: 1px solid var(--at-border); border-radius: 8px; padding: 18px; margin-top: 18px; }.section-heading p { color:var(--at-text-muted); font-size:12px; margin:4px 0 0; }.table-scroll { overflow-x:auto; } table { width:100%; border-collapse:collapse; text-align:left; font-size:13px; } th { background:var(--at-surface-muted); color:var(--at-text-muted); font-size:11px; text-transform:uppercase; letter-spacing:.03em; } th, td { padding:10px 12px; border-bottom:1px solid var(--at-border); } td small { display:block; color:var(--at-text-muted); font-size:11px; margin-top:3px; white-space:nowrap; } .urgency-overdue > td:first-child { box-shadow:inset 3px 0 var(--at-overdue); }.urgency-dueSoon > td:first-child { box-shadow:inset 3px 0 var(--at-due-soon); }.urgency-badge { display:inline-block; border-radius:999px; padding:3px 7px; font-size:10px; font-weight:700; text-transform:uppercase; }.urgency-badge.overdue { color:var(--at-overdue); background:color-mix(in srgb, var(--at-unsuccessful) 10%, var(--at-surface)); }.urgency-badge.dueSoon { color:var(--at-due-soon); background:color-mix(in srgb, var(--at-due-soon) 10%, var(--at-surface)); }.urgency-badge.neutral { color:var(--at-text-muted); background:var(--at-surface-muted); }.items { list-style:none; padding:0; margin:12px 0 0; }.items li { padding:10px 0; border-top:1px solid var(--at-border); }.items p, .items small { color:var(--at-text-muted); font-size:12px; margin:4px 0 0; }.activity li { display:block; }.empty { color:var(--at-text-muted); font-size:14px; margin:18px 0 0; }a { color:var(--at-link); text-underline-offset:3px; }
@media (max-width:800px) { .metrics { grid-template-columns:repeat(2, minmax(0, 1fr)); } }@media (max-width:480px) { .metrics { grid-template-columns:repeat(2,minmax(0,1fr)); }.panel { padding:14px; } }
}
</style>
