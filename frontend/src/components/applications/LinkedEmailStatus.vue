<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import Button from 'primevue/button'
import { request } from '../../api/client'
import { t, errorText } from '../../i18n'
import EmailReference from '../../EmailReference.vue'

interface Scan { id: string; state: string; message: string | null; reference: string; result: { kind?: string; interview_id?: string } | null }
const props = defineProps<{ applicationId: string; reference: string | null }>()
const emit = defineEmits<{ changed: [] }>()
const rows = ref<Scan[]>([])
const error = ref('')
const busy = ref(false)
const checked = ref(false)
let timer: ReturnType<typeof setInterval> | undefined
let disposed = false
let generation = 0
const active = (state: string) => ['PENDING', 'PROCESSING', 'AI_PENDING', 'WAITING_CONNECTION'].includes(state)
const label = (state: string) => t(({ PENDING: 'Email scan queued', PROCESSING: 'Reading linked email…', AI_PENDING: 'Waiting for AI classification', WAITING_CONNECTION: 'Gmail connection needed', DONE: 'Email processed', REVIEW: 'Email needs review', CANCELLED: 'Email unlinked' } as Record<string, string>)[state] ?? 'Email needs review')

async function load() {
  const token = ++generation
  try {
    const data = await request<Scan[]>(`/api/applications/${encodeURIComponent(props.applicationId)}/linked-emails`)
    if (disposed || token !== generation) return
    const completed = data.some(row => row.state === 'DONE' && rows.value.some(old => old.id === row.id && old.state !== 'DONE'))
    rows.value = data
    error.value = ''
    if (completed) emit('changed')
  } catch (e) {
    if (!disposed && token === generation) error.value = e instanceof Error ? e.message : t('Could not scan linked emails.')
  }
}

async function scan() {
  const token = ++generation
  busy.value = true
  try {
    const data = await request<Scan[]>(`/api/applications/${encodeURIComponent(props.applicationId)}/linked-emails/scan`, { method: 'POST' })
    if (disposed || token !== generation) return
    rows.value = data
    checked.value = true
    error.value = ''
  } catch (e) { if (!disposed && token === generation) error.value = e instanceof Error ? e.message : t('Could not scan linked emails.') }
  finally { busy.value = false }
}

watch(() => [props.applicationId, props.reference], () => { rows.value = []; checked.value = false; void load() })
onMounted(() => {
  void load()
  // Poll only queued work; refreshing the interview list never invents a scan.
  timer = setInterval(() => { if (!busy.value && rows.value.some(row => active(row.state))) void load() }, 2000)
})
onUnmounted(() => { disposed = true; generation++; if (timer) clearInterval(timer) })
</script>

<template>
  <section v-if="reference?.trim()" class="linked-email-status" :aria-label="t('Linked email processing')">
    <div><strong>{{ t('Linked email processing') }}</strong><Button type="button" size="small" :disabled="busy || rows.some(row => row.state === 'PROCESSING')" :loading="busy" @click="scan">{{ t('Scan linked emails') }}</Button></div>
    <p v-if="error" role="alert">{{ errorText(error) }}</p>
    <p v-if="checked && !rows.length">{{ t('Add a Gmail message link or message ID to scan its contents.') }}</p>
    <ul v-if="rows.length" aria-live="polite"><li v-for="row in rows" :key="row.id"><span>{{ label(row.state) }}</span> <EmailReference :reference="row.reference" /><p v-if="row.message">{{ t(row.message) }}</p></li></ul>
  </section>
</template>

<style scoped>
.linked-email-status { margin: 1rem 0; padding: 1rem; border: 1px solid var(--at-border, #ccd4df); border-radius: .5rem; }
.linked-email-status > div { display: flex; align-items: center; justify-content: space-between; gap: 1rem; flex-wrap: wrap; }
ul { margin-bottom: 0; } li p { margin: .25rem 0 .75rem; }
</style>
