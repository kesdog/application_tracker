<script setup lang="ts">
import { onMounted, onUnmounted, ref, useId } from 'vue'
import Button from 'primevue/button'
import { t, errorText } from '../../i18n'
import { getGeneralResume, uploadGeneralResume, deleteGeneralResume, type GeneralResume } from '../../api'

const resume = ref<GeneralResume | null>(null)
const file = ref<File | null>(null)
const uploadFormId = useId()
const editing = ref(false)
const busy = ref(false)
const loading = ref(true)
const error = ref('')
const notice = ref('')
async function load() {
  error.value = ''
  try { resume.value = await getGeneralResume() }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to load the general CV.') }
  finally { loading.value = false }
}
async function upload() {
  if (!file.value || busy.value || loading.value) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    resume.value = await uploadGeneralResume(file.value)
    closeEditor()
    notice.value = t('General CV saved.')
  }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to save the general CV.') }
  finally { busy.value = false }
}
async function remove() {
  busy.value = true; error.value = ''; notice.value = ''
  try {
    await deleteGeneralResume()
    resume.value = null
    closeEditor()
    notice.value = t('General CV removed.')
  }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to remove the general CV.') }
  finally { busy.value = false }
}
function closeEditor() {
  editing.value = false
  file.value = null
}
function changed(event: Event) {
  if (!busy.value && !editing.value && (event as CustomEvent).detail?.topic === 'documents.updated') void load()
}
defineExpose({ refresh: () => !busy.value && !editing.value ? load() : Promise.resolve() })
onMounted(() => { void load(); window.addEventListener('tracker:invalidate', changed) })
onUnmounted(() => window.removeEventListener('tracker:invalidate', changed))
</script>

<template>
  <section :aria-busy="busy || loading">
    <p class="hint resume-purpose">{{ t('Default CV for follow-ups.') }}</p>
    <p v-if="loading" class="hint" role="status">{{ t('Loading documents…') }}</p>
    <div v-else class="resume-row">
      <div v-if="resume" class="resume-file">
        <i class="pi pi-file" aria-hidden="true" />
        <div>
          <strong>{{ resume.filename }}</strong>
          <p v-if="resume.status !== 'available'" class="hint">{{ resume.status === 'encrypted' ? t('Password-protected') : t('No readable text') }}</p>
          <p v-if="resume.truncated" class="hint">{{ t('Text shortened') }}</p>
        </div>
      </div>
      <p v-else-if="!error" class="hint">{{ t('No general CV uploaded.') }}</p>
      <div class="resume-actions">
        <Button type="button" size="small" outlined icon="pi pi-upload" :label="resume ? t('Replace') : t('Add CV')" :aria-label="resume ? t('Replace general CV') : t('Add CV')" :aria-expanded="editing" :aria-controls="uploadFormId" :disabled="busy" @click="editing ? closeEditor() : editing = true" />
        <Button v-if="resume" type="button" size="small" severity="secondary" text icon="pi pi-trash" :label="t('Remove')" :aria-label="t('Remove general CV')" :disabled="busy" @click="remove" />
      </div>
    </div>
    <form v-show="editing" :id="uploadFormId" class="resume-form" @submit.prevent="upload">
      <label>
        {{ t('Choose a general CV') }}
        <input v-if="editing" type="file" accept=".pdf,.docx,.txt,.md" :aria-describedby="`${uploadFormId}-formats`" :disabled="busy" @change="file = ($event.target as HTMLInputElement).files?.[0] ?? null" />
      </label>
      <p :id="`${uploadFormId}-formats`" class="hint">{{ t('PDF, DOCX, UTF-8 text or Markdown. Maximum 20 MiB per file.') }} {{ t('Workspace backups include this file.') }}</p>
      <div class="resume-actions">
        <Button type="submit" size="small" icon="pi pi-check" :label="t('Save CV')" :loading="busy" :disabled="busy || !file" />
        <Button type="button" size="small" severity="secondary" text :label="t('Cancel')" :disabled="busy" @click="closeEditor" />
      </div>
    </form>
    <p v-if="error" class="at-message error" role="alert">{{ errorText(error) }}</p>
    <p v-if="notice" class="at-message success" role="status">{{ notice }}</p>
  </section>
</template>

<style scoped>
.hint { color:var(--at-text-muted); font-size:.875rem; line-height:1.5; }
.resume-purpose { margin:4px 0 12px; }
.resume-row { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px 16px; padding:8px 10px; border-radius:6px; background:var(--at-surface-muted); }
.resume-row p { margin:0; }
.resume-file { display:flex; flex:1 1 260px; align-items:flex-start; gap:8px; min-width:0; overflow-wrap:anywhere; }
.resume-file > i { color:var(--at-primary); margin-top:3px; }
.resume-actions { display:flex; flex-wrap:wrap; gap:6px; }
.resume-form { margin-top:12px; padding:12px; border:1px solid var(--at-border); border-radius:6px; }
.resume-form label { display:grid; gap:6px; font-weight:600; font-size:.875rem; }
.resume-form input { width:100%; min-width:0; font:inherit; font-weight:400; }
.resume-form p { margin:6px 0 10px; }
@media (max-width:680px) {
  .resume-actions :deep(button) { min-height:44px; }
}
</style>
