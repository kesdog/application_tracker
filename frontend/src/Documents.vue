<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import Button from 'primevue/button'
import GeneralResume from './components/settings/GeneralResume.vue'
import { t, errorText, intlLocale } from './i18n'
import { listLibraryDocuments, uploadLibraryDocument, deleteLibraryDocument, libraryDocumentContentUrl, type DocumentType, type LibraryDocument } from './api'
import { syncClient } from './syncClient'

const rows = ref<LibraryDocument[]>([])
const kind = ref<DocumentType>('CV')
const file = ref<File | null>(null)
const input = ref<HTMLInputElement | null>(null)
const addingFile = ref(false)
const pendingRemoval = ref<string | null>(null)
const busy = ref(false)
const loading = ref(true)
const loadFailed = ref(false)
const error = ref('')
const notice = ref('')
const refreshing = ref(false)
const generalResume = ref<InstanceType<typeof GeneralResume> | null>(null)

async function refresh() {
  if (busy.value || refreshing.value) return
  refreshing.value = true; notice.value = ''
  let syncError = ''
  try {
    const status = await syncClient.status()
    if (status.initialized) {
      const result = await syncClient.run()
      if (result.error) throw new Error(result.error)
    }
  } catch (reason) { syncError = reason instanceof Error ? reason.message : t('Sync failed.') }
  try {
    await Promise.all([load(), generalResume.value?.refresh()])
    if (syncError) error.value = syncError
  } finally { refreshing.value = false }
}

function changed(event: Event) {
  if (!busy.value && !refreshing.value && !loading.value && (event as CustomEvent).detail?.topic === 'documents.updated') void load()
}

async function load() {
  loading.value = true
  error.value = ''
  loadFailed.value = false
  try { rows.value = await listLibraryDocuments() }
  catch (reason) {
    loadFailed.value = true
    error.value = reason instanceof Error ? reason.message : t('Unable to load your documents.')
  }
  finally { loading.value = false }
}

function chooseFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
}

async function upload() {
  if (busy.value || refreshing.value || !file.value) return
  busy.value = true; error.value = ''; notice.value = ''; pendingRemoval.value = null
  try {
    const row = await uploadLibraryDocument(kind.value, file.value)
    rows.value = [row, ...rows.value]
    file.value = null
    if (input.value) input.value.value = ''
    addingFile.value = false
    notice.value = t('Uploaded {p0}.', { p0: row.filename })
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to upload the document.') }
  finally { busy.value = false }
}

async function remove(row: LibraryDocument) {
  if (busy.value || refreshing.value || pendingRemoval.value !== row.id) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    await deleteLibraryDocument(row.id)
    rows.value = rows.value.filter(item => item.id !== row.id)
    pendingRemoval.value = null
    notice.value = t('Removed {p0}.', { p0: row.filename })
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to remove the document.') }
  finally { busy.value = false }
}

function sizeLabel(bytes: number) {
  const mb = bytes >= 1024 * 1024
  return t(mb ? '{p0} MiB' : '{p0} KiB', { p0: new Intl.NumberFormat(intlLocale.value, { maximumFractionDigits: 1 })
    .format(mb ? bytes / (1024 * 1024) : Math.max(0.1, bytes / 1024)) })
}

onMounted(() => { void load(); window.addEventListener('tracker:invalidate', changed) })
onUnmounted(() => window.removeEventListener('tracker:invalidate', changed))
</script>

<template>
  <section class="documents-page" aria-labelledby="documents-heading">
    <h2 id="documents-heading" class="sr-only">{{ t('Documents') }}</h2>
    <div class="documents-toolbar"><Button type="button" severity="secondary" icon="pi pi-refresh" :label="t('Refresh documents')" :loading="refreshing" :disabled="busy || loading || refreshing" @click="refresh" /></div>

    <section class="document-panel" aria-labelledby="general-cv-heading">
      <h3 id="general-cv-heading"><i class="pi pi-id-card heading-icon" aria-hidden="true" />{{ t('General CV') }}</h3>
      <GeneralResume ref="generalResume" />
    </section>

    <section class="document-panel" aria-labelledby="library-heading" :aria-busy="loading">
      <div class="section-heading">
        <div class="section-title">
          <h3 id="library-heading">{{ t('Document library') }}</h3>
          <span v-if="rows.length" class="file-count">{{ rows.length }}</span>
        </div>
        <Button type="button" size="small" icon="pi pi-plus" :label="t('Add a file')" :aria-expanded="addingFile" aria-controls="library-upload" :disabled="busy || refreshing" @click="addingFile = !addingFile" />
      </div>
      <form v-show="addingFile" id="library-upload" class="upload-panel" @submit.prevent="upload">
          <p class="hint" id="upload-formats">{{ kind === 'COVER_LETTER' ? t('Motivation letters: PDF or UTF-8 TXT, up to 2 MiB. PDFs need readable text and are rebuilt without active content or the original layout. Image-only PDFs are not supported.') : t('PDF, DOCX, UTF-8 text or Markdown. Maximum 20 MiB per file.') }}</p>
          <div class="upload-fields">
            <label>{{ t('Document type') }}
              <select v-model="kind" :disabled="busy || loading || refreshing"><option value="CV">{{ t('Resume or CV') }}</option><option value="COVER_LETTER">{{ t('Motivation letter') }}</option></select>
            </label>
            <label>{{ t('Upload file') }}
              <input ref="input" type="file" :accept="kind === 'COVER_LETTER' ? '.pdf,.txt' : '.pdf,.docx,.txt,.md'" aria-describedby="upload-formats" :disabled="busy || loading || refreshing" @change="chooseFile" />
            </label>
            <Button type="submit" icon="pi pi-upload" :loading="busy && !pendingRemoval" :disabled="busy || loading || refreshing || loadFailed || !file" :label="t('Upload document')" />
          </div>
      </form>
      <p v-if="error" class="at-message error" role="alert">{{ errorText(error) }}</p>
      <p v-if="notice" class="at-message success" role="status">{{ notice }}</p>
      <p v-if="loading" class="hint" role="status">{{ t('Loading documents…') }}</p>
      <Button v-else-if="loadFailed" type="button" severity="secondary" text icon="pi pi-refresh" :label="t('Retry')" @click="load" />
      <p v-else-if="!rows.length" class="empty"><i class="pi pi-folder-open" aria-hidden="true" />{{ t('Add a CV or motivation letter to reuse in follow-ups.') }}</p>
      <ul v-else class="document-list">
        <li v-for="row in rows" :key="row.id">
          <div class="document-row">
            <i :class="['pi', row.type === 'CV' ? 'pi-id-card' : 'pi-envelope', 'document-icon']" aria-hidden="true" />
            <div class="file-details">
              <strong>{{ row.filename }}</strong>
              <p class="hint">{{ row.type === 'CV' ? t('Resume or CV') : t('Motivation letter') }} · {{ sizeLabel(row.size_bytes) }} · {{ new Date(row.created_at).toLocaleDateString(intlLocale) }}</p>
              <div class="file-statuses">
                <span v-if="row.status === 'available'" class="file-status ready"><i class="pi pi-check-circle" aria-hidden="true" />{{ t('Available for follow-ups') }}</span>
                <span v-else class="file-status warning"><i :class="['pi', row.status === 'encrypted' ? 'pi-lock' : 'pi-exclamation-circle']" aria-hidden="true" />{{ row.status === 'encrypted' ? t('Password-protected') : t('No readable text') }}</span>
                <span v-if="row.truncated" class="file-status">{{ t('Text shortened') }}</span>
              </div>
              <p v-if="row.status !== 'available'" class="hint">{{ row.status === 'encrypted' ? t('Upload an unlocked copy to use it in follow-ups.') : t('Upload a searchable copy to use it in follow-ups.') }}</p>
            </div>
            <div class="file-actions">
              <a :href="libraryDocumentContentUrl(row.id)" :download="row.filename" :aria-label="t('Download {p0}', { p0: row.filename })"><i class="pi pi-download" aria-hidden="true" />{{ t('Download') }}</a>
              <Button type="button" severity="secondary" text size="small" icon="pi pi-trash" :label="t('Remove')" :disabled="busy || refreshing" :aria-label="t('Remove {p0}', { p0: row.filename })" @click="pendingRemoval = row.id" />
            </div>
          </div>
          <div v-if="pendingRemoval === row.id" class="remove-confirm">
            <p>{{ t('Remove {p0} from your library?', { p0: row.filename }) }}</p>
            <Button type="button" severity="danger" :loading="busy" @click="remove(row)">{{ t('Remove document') }}</Button>
            <Button type="button" severity="secondary" text :disabled="busy" @click="pendingRemoval = null">{{ t('Cancel') }}</Button>
          </div>
        </li>
      </ul>
    </section>
  </section>
</template>

<style scoped>
.documents-page { max-width:68rem; }
.documents-toolbar { display:flex; justify-content:flex-end; margin-bottom:12px; }
.documents-page > h2 { margin:0 0 16px; }
.document-panel { padding:24px; margin-bottom:24px; border:1px solid var(--at-border); border-radius:12px; background:var(--at-surface); }
.hint { color: var(--at-text-muted); font-size: .875rem; line-height: 1.5; }
.section-heading, .section-title { display:flex; align-items:center; gap:10px; }
.section-heading { justify-content:space-between; flex-wrap:wrap; }
.document-panel h3 { margin:0; }
.file-count { border-radius:999px; padding:2px 8px; background:var(--at-surface-muted); color:var(--at-text-muted); font-size:.8125rem; }
.heading-icon { margin-inline-end:8px; color:var(--at-primary); }
.upload-panel { margin-top:20px; padding:20px; border:1px solid var(--at-border); border-radius:8px; background:var(--at-background); }
.upload-panel > p { margin:0 0 12px; }
.upload-fields { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); align-items:end; gap:20px; }
.upload-fields > button { justify-self:start; }
.upload-fields label { display: grid; gap: 6px; min-width: 0; font-weight: 600; }
.upload-fields select, .upload-fields input { width:100%; min-width:0; min-height: 40px; padding: 8px; font: inherit; font-size: .875rem; color: var(--at-text); background: var(--at-surface); border: 1px solid var(--at-border); border-radius: 6px; }
.document-list { list-style: none; padding: 0; margin: 12px 0 0; }
.document-list li { border-top: 1px solid var(--at-border); padding: 14px 0; }
.document-list li:last-child { padding-bottom:0; }
.document-row { display:grid; grid-template-columns:36px minmax(0,1fr) auto; align-items:start; gap:12px; }
.document-icon { display: grid; place-items: center; width: 36px; height: 36px; background: var(--at-surface-muted); color: var(--at-primary); border-radius: 6px; }
.file-details { min-width: 0; overflow-wrap: anywhere; }
.file-details strong { line-height:1.45; }
.file-details p { margin:4px 0 0; }
.file-statuses { display:flex; gap:6px; flex-wrap:wrap; margin-top:7px; }
.file-status { display:inline-flex; align-items:center; gap:6px; max-width:100%; border-radius:5px; background:var(--at-surface-muted); color:var(--at-text); padding:3px 7px; font-size:.75rem; line-height:1.4; }
.file-status.ready { background:color-mix(in srgb,var(--at-successful) 12%,var(--at-surface)); }
.file-status.warning { background:color-mix(in srgb,var(--at-due-soon) 14%,var(--at-surface)); }
.file-actions, .remove-confirm { display:flex; align-items:center; gap:6px; flex-wrap:wrap; }
.file-actions a { display:inline-flex; align-items:center; gap:6px; min-height:40px; padding:6px 8px; font-size:.875rem; }
.remove-confirm { margin-top:10px; padding:10px 12px; border-radius:6px; background:var(--at-surface-muted); }
.remove-confirm p { flex:1 1 220px; margin:0; overflow-wrap:anywhere; }
.empty { display:flex; align-items:baseline; gap:8px; margin:10px 0 0; color:var(--at-text-muted); font-size:.875rem; }
@media (max-width: 680px) {
  .document-row { grid-template-columns:36px minmax(0,1fr); row-gap:3px; }
  .file-actions { grid-column:2; }
  .file-actions a, .file-actions :deep(button), .section-heading :deep(button) { min-height:44px; }
}
@media (max-width: 480px) {
  .document-panel, .upload-panel { padding:18px; }
  .upload-fields { grid-template-columns:minmax(0,1fr); }
}
</style>
