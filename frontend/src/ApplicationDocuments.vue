<script setup lang="ts">
import { t, messageText, errorText } from './i18n'

import Select from 'primevue/select'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import MotivationLetterEditor from './MotivationLetterEditor.vue'
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { createDocument, documentContentUrl, listDocuments, type ApplicationDocument, type DocumentType } from './api'

const props = defineProps<{ applicationId: string }>()
const emit = defineEmits<{ changed: [] }>()
const documents = ref<ApplicationDocument[]>([])
const loading = ref(true)
const letterOpen = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const selectedFile = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const form = reactive<{ document_type: DocumentType; filename: string; external_reference: string }>({
  document_type: 'CV', filename: '', external_reference: '',
})

function isWebReference(value: string | null) {
  return Boolean(value && /^https?:\/\//i.test(value))
}

function chooseFile(event: Event) {
  selectedFile.value = (event.target as HTMLInputElement).files?.[0] ?? null
  if (selectedFile.value) form.external_reference = ''
}

function useReference() {
  selectedFile.value = null
  if (fileInput.value) fileInput.value.value = ''
}

async function load() {
  loading.value = true; error.value = ''
  try { documents.value = await listDocuments(props.applicationId) }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t("Unable to load documents.") }
  finally { loading.value = false }
}

async function submit() {
  error.value = ''; success.value = ''
  const reference = form.external_reference.trim()
  if (Boolean(selectedFile.value) === Boolean(reference)) {
    error.value = t("Choose one uploaded file or enter one reference.")
    return
  }
  if (reference && !form.filename.trim()) {
    error.value = t("Add a filename for this reference.")
    return
  }
  saving.value = true
  try {
    const saved = await createDocument(props.applicationId, {
      document_type: form.document_type,
      file: selectedFile.value ?? undefined,
      filename: form.filename.trim() || undefined,
      external_reference: reference || undefined,
    })
    await load()
    selectedFile.value = null
    form.filename = ''; form.external_reference = ''
    if (fileInput.value) fileInput.value.value = ''
    success.value = t("Attached {p0}.", { p0: saved.filename })
    emit('changed')
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : t("Unable to attach document.")
  } finally { saving.value = false }
}

function invalidated(event: Event) {
  const detail = (event as CustomEvent).detail
  if (detail.topic === 'document.updated' && detail.application_id === props.applicationId) void load()
}
onMounted(() => { void load(); window.addEventListener('tracker:invalidate', invalidated) })
onUnmounted(() => window.removeEventListener('tracker:invalidate', invalidated))
</script>

<template>
  <section class="panel" :aria-label="t('Documents')">
    <div class="section-heading"><h3>{{ t('Application documents') }}</h3><span v-if="!loading" class="file-count">{{ documents.length }}</span></div>
    <details class="attach-panel"><summary><i class="pi pi-paperclip" aria-hidden="true" /> {{ t("Attach CV or cover letter") }}</summary>
    <form class="document-form" @submit.prevent="submit">
      <fieldset :disabled="saving">
        <div class="grid">
          <label>{{ t("Document type") }}<Select class="at-form-control" :aria-label="t('Document type')" v-model="form.document_type" :disabled="saving" :options="[{ value: 'CV', label: 'CV' }, { value: 'COVER_LETTER', get label() { return t('Cover letter') } }]" option-label="label" option-value="value" option-disabled="disabled" /></label>
          <label>{{ t("Upload file") }}<input ref="fileInput" type="file" :accept="form.document_type === 'COVER_LETTER' ? '.pdf,.txt' : undefined" @change="chooseFile" /></label>
        </div>
        <div class="reference-fields">
          <p class="hint"><i class="pi pi-link" aria-hidden="true" /> {{ t('Or save a reference to a document elsewhere.') }}</p>
          <div class="grid">
            <label>{{ t("Reference filename") }}<InputText class="at-form-control" v-model="form.filename" maxlength="500" :placeholder="t('cv-product-engineer.pdf')" /></label>
            <label>{{ t("External or local reference") }}<InputText class="at-form-control" v-model="form.external_reference" maxlength="2048" :placeholder="t('https://… or C:\\Documents\\…')" @input="useReference" /></label>
          </div>
        </div>
      </fieldset>
      <p v-if="form.document_type === 'COVER_LETTER'" class="hint">{{ t('Motivation letters: PDF or UTF-8 TXT, up to 2 MiB. PDFs need readable text and are rebuilt without active content or the original layout. Image-only PDFs are not supported.') }}</p>
      <Button class="primary" type="submit" icon="pi pi-paperclip" :disabled="saving" :loading="saving" :label="saving ? t('Attaching…') : t('Attach document')" />
    </form>
    </details>
    <details @toggle="letterOpen ||= ($event.target as HTMLDetailsElement).open"><summary>{{ t('Create a motivation letter (optional)') }}</summary><MotivationLetterEditor v-if="letterOpen" :application-id="applicationId" :documents="documents" @changed="load(); emit('changed')" /></details>
    <p v-if="error" class="at-message error" role="alert">{{ errorText(String((error) ?? '')) }}</p><p v-if="success" class="at-message success" role="status">{{ success }}</p>
    <p v-if="loading && !documents.length" class="empty" role="status">{{ t("Loading documents…") }}</p>
    <div v-else-if="!documents.length && !error" class="empty"><i class="pi pi-folder-open" aria-hidden="true" /><p>{{ t('No documents attached to this application yet.') }}</p></div>
    <ul v-if="documents.length" class="document-list">
      <li v-for="document in documents" :key="document.id">
        <i :class="['pi', document.type === 'CV' ? 'pi-id-card' : 'pi-envelope', 'document-icon']" aria-hidden="true" />
        <div class="file-details">
          <strong>{{ document.filename }}</strong>
          <p>{{ document.type === 'CV' ? 'CV' : t('Cover letter') }} · {{ document.storage_path ? t('Uploaded file') : isWebReference(document.external_reference) ? t('Web reference') : t('Local reference') }}</p>
          <p v-if="!document.storage_path && !isWebReference(document.external_reference)">{{ document.external_reference }}</p>
        </div>
        <div v-if="document.storage_path || isWebReference(document.external_reference)" class="file-actions">
          <a v-if="document.storage_path" :href="documentContentUrl(applicationId, document.id)" :aria-label="t('Download {p0}', { p0: document.filename })"><i class="pi pi-download" aria-hidden="true" />{{ t('Download') }}</a>
          <a v-else :href="document.external_reference!" target="_blank" rel="noopener noreferrer"><i class="pi pi-external-link" aria-hidden="true" />{{ t('Open reference') }}</a>
        </div>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.panel { background:var(--at-surface); border:1px solid var(--at-border); border-radius:8px; padding:20px; margin:0 0 16px; }
.section-heading { display:flex; align-items:center; gap:10px; }
.file-count { border-radius:999px; padding:2px 8px; background:var(--at-surface-muted); color:var(--at-text-muted); font-size:.8125rem; }
.attach-panel { margin-block:12px 4px; }
summary { width:fit-content; max-width:100%; cursor:pointer; border-radius:6px; padding:10px 12px; background:var(--at-surface-muted); color:var(--at-text); font-size:.875rem; font-weight:600; }
summary i { margin-inline:4px; color:var(--at-primary); }
.document-form { margin-top:10px; padding:12px; border:1px solid var(--at-border); border-radius:6px; }
fieldset { border:0; padding:0; margin:0 0 14px; min-width:0; }
.grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }
.reference-fields { border-top:1px solid var(--at-border); margin-top:12px; }
label { min-width:0; font-size:.875rem; font-weight:600; }
input[type=file] { display:block; width:100%; min-width:0; margin-top:7px; padding:8px; border:1px solid var(--at-border); border-radius:6px; font:inherit; font-weight:400; }
.hint, .empty, .file-details p { color:var(--at-text-muted); font-size:.875rem; line-height:1.5; }
.empty { display:flex; align-items:center; gap:10px; border:1px dashed var(--at-border); border-radius:6px; padding:12px; margin:12px 0 0; }
.empty p { margin:0; }
.document-list { list-style:none; padding:0; margin:12px 0 0; }
.document-list li { display:grid; grid-template-columns:36px minmax(0,1fr) auto; align-items:start; gap:12px; border-top:1px solid var(--at-border); padding:14px 0; }
.document-list li:last-child { padding-bottom:0; }
.document-icon { display:grid; place-items:center; width:36px; height:36px; border-radius:6px; background:var(--at-surface-muted); color:var(--at-primary); }
.file-details { min-width:0; overflow-wrap:anywhere; }
.file-details strong { line-height:1.45; }
.file-details p { margin:4px 0 0; }
.file-actions a { display:inline-flex; align-items:center; gap:6px; min-height:40px; padding:6px 8px; font-size:.875rem; }
@media (max-width:680px) {
  .grid { grid-template-columns:1fr; }
  .panel { padding:14px; }
  .document-list li { grid-template-columns:36px minmax(0,1fr); row-gap:3px; }
  .file-actions { grid-column:2; }
  .file-actions a { min-height:44px; }
}
</style>
