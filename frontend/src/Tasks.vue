<script setup lang="ts">
import { t, messageText, errorText } from './i18n'

import PageTabs from './components/shared/PageTabs.vue'
import Button from 'primevue/button'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { listTasks, updateTask, type TaskListItem } from './api'
import { dateTimeText } from './dateText'
import Pagination from './Pagination.vue'
import AppTag from './components/shared/AppTag.vue'
import { taskStatusMeta, urgencyMeta } from './presentation/taskPresentation'

const tasks = ref<TaskListItem[]>([])
const loading = ref(false)
const error = ref('')
const pendingPage = ref(1)
const finishedPage = ref(1)
const pageSize = 10
const pending = computed(() => tasks.value.filter(item => item.status === 'PENDING'))
const finished = computed(() => tasks.value.filter(item => item.status !== 'PENDING'))
const visiblePending = computed(() => pending.value.slice((pendingPage.value - 1) * pageSize, pendingPage.value * pageSize))
const visibleFinished = computed(() => finished.value.slice((finishedPage.value - 1) * pageSize, finishedPage.value * pageSize))
watch(() => pending.value.length, total => { pendingPage.value = Math.min(pendingPage.value, Math.max(1, Math.ceil(total / pageSize))) })
watch(() => finished.value.length, total => { finishedPage.value = Math.min(finishedPage.value, Math.max(1, Math.ceil(total / pageSize))) })

async function load() {
  loading.value = true; error.value = ''
  try { tasks.value = await listTasks(); pendingPage.value = 1; finishedPage.value = 1 }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t("Unable to load tasks.") }
  finally { loading.value = false }
}

async function setStatus(item: TaskListItem, status: TaskListItem['status']) {
  loading.value = true; error.value = ''
  try {
    const saved = await updateTask(item.application_id, item.id, { status })
    tasks.value = tasks.value.map(row => row.id === saved.id ? { ...row, ...saved } : row)
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t("Unable to update task.") }
  finally { loading.value = false }
}

const onInvalidation = () => { void load() }
onMounted(() => { void load(); window.addEventListener('tracker:invalidate', onInvalidation) })
onUnmounted(() => window.removeEventListener('tracker:invalidate', onInvalidation))
</script>

<template>
  <section aria-labelledby="tasks-page-title">
    <div class="page-heading"><div><h2 id="tasks-page-title" class="sr-only">{{ t("Tasks") }}</h2></div><Button type="button" class="mobile-icon-button" :icon="loading ? 'pi pi-spinner pi-spin' : 'pi pi-refresh'" :label="loading ? t('Working…') : t('Refresh')" :aria-label="loading ? t('Working…') : t('Refresh')" :title="t('Refresh')" :disabled="loading" @click="load" /></div>
    <p v-if="error" class="at-message error" role="alert">{{ errorText(String((error) ?? '')) }}</p>
    <p v-if="loading && !tasks.length" role="status">{{ t("Loading tasks…") }}</p>
    <div v-else-if="!tasks.length" class="empty-panel">{{ t("No tasks yet. Add one from an application.") }}</div>
    <template v-else>
      <PageTabs :label="t('Tasks views')" :tabs="[{ value: 'current', get label() { return t('To do') }, count: pending.length }, { value: 'history', get label() { return t('History') }, count: finished.length }]">
      <template #current><p v-if="!pending.length" class="empty-panel">{{ t("Nothing to do right now.") }}</p>

      <div class="task-list"><article v-for="item in visiblePending" :key="item.id" class="task-row" :class="{ overdue: urgencyMeta(item.due_at).tone === 'overdue' }">
        <div><p class="due">{{ item.title }}</p><AppTag v-bind="urgencyMeta(item.due_at)" /><time v-if="item.due_at" :datetime="item.due_at" class="exact task-date">{{ dateTimeText(item.due_at) }}</time><p class="context"><a :href="`#/applications/${item.application.id}`">{{ item.application.job_title }}</a> · {{ item.application.company }}</p><details v-if="item.description" class="task-details"><summary>{{ t("Details") }}</summary><p v-if="item.description" class="description">{{ item.description }}</p></details></div>
        <div class="actions"><Button type="button" :disabled="loading" @click="setStatus(item, 'COMPLETED')">{{ t("Complete") }}</Button><Button type="button" :disabled="loading" @click="setStatus(item, 'CANCELLED')">{{ t("Cancel") }}</Button></div>
      </article><Pagination v-model:page="pendingPage" :total="pending.length" :page-size="pageSize" :label="t('tasks')" /></div>
      </template><template #history><p v-if="!finished.length" class="empty-panel">{{ t("No history yet.") }}</p><template v-if="finished.length"><div class="task-list"><article v-for="item in visibleFinished" :key="item.id" class="task-row muted-row"><div><p class="due">{{ item.title }}</p><AppTag v-bind="taskStatusMeta[item.status]" /><p class="context"><a :href="`#/applications/${item.application.id}`">{{ item.application.job_title }}</a> · {{ item.application.company }}</p></div><Button type="button" :disabled="loading" @click="setStatus(item, 'PENDING')">{{ t("Reopen") }}</Button></article><Pagination v-model:page="finishedPage" :total="finished.length" :page-size="pageSize" :label="t('completed tasks')" /></div></template>
      </template></PageTabs>
    </template>
  </section>
</template>

<style scoped>
@layer legacy {
.page-heading, .task-row, .actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.group-title { margin: 28px 0 12px; } .group-title span { color: var(--at-text-muted); font-size: 13px; font-weight: 400; }
.task-list { background: var(--at-surface); border: 1px solid var(--at-border); border-radius: 8px; overflow: hidden; }
.task-row { padding: 12px 14px; border-bottom: 1px solid var(--at-border); align-items: flex-start; } .task-row:last-child { border-bottom: 0; }
.task-row.overdue { box-shadow:inset 3px 0 var(--at-overdue); background:color-mix(in srgb, var(--at-overdue) 6%, var(--at-surface)); }.actions { flex-wrap:wrap; }
.due { font-weight: 700; margin: 0 0 6px; } .context, .description, .exact { color: var(--at-text-muted); font-size: 13px; margin: 5px 0; }
.muted-row { background: var(--at-surface-muted); } .finished-title { margin-top: 36px; } a { color: var(--at-link); text-underline-offset: 3px; }
.empty-panel { background: var(--at-surface); border: 1px solid var(--at-border); border-radius: 8px; padding: 32px; color: var(--at-text-muted); }
@media (max-width: 600px) { .task-row { flex-direction: column; } }
}
summary { cursor:pointer; font-size:13px; color:var(--at-text-muted); margin-top:10px; }
.task-date { margin-inline-start:8px; }
</style>
