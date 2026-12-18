<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import Button from 'primevue/button'
import TemplateField from './components/shared/TemplateField.vue'
import { t, errorText } from './i18n'
import { getAIConnections, getAIModels, type AIConnections, type AIProvider } from './aiConnections'
import { getMotivationLetter, renderMotivationLetter, saveMotivationLetter, generateMotivationLetter, readMotivationLetter, documentContentUrl, type LetterContext, type ApplicationDocument } from './api'

const props = defineProps<{ applicationId: string; documents: ApplicationDocument[] }>()
const emit = defineEmits<{ changed: [] }>()
const context = ref<LetterContext | null>(null)
const body = ref(''), language = ref(''), instructions = ref(''), selected = ref('')
const busy = ref(false), error = ref(''), notice = ref('')
const connections = ref<AIConnections | null>(null)
const provider = ref<AIProvider>('chatgpt'), model = ref('')
const models = ref<{ id: string; name: string }[]>([])
const preview = ref<{ body: string; expected_context: string } | null>(null)
const expectedContext = ref<string | undefined>()
const saved = ref<ApplicationDocument | null>(null)
let modelVersion = 0
watch([language, instructions, provider, model], () => { preview.value = null })

async function perform(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true; error.value = ''; notice.value = ''
  try { await action() }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to prepare the motivation letter.') }
  finally { busy.value = false }
}
async function loadModels() {
  const version = ++modelVersion
  models.value = []; model.value = ''
  try {
    const result = await getAIModels(provider.value)
    if (version === modelVersion) { models.value = result; model.value = result[0]?.id ?? '' }
  } catch (reason) { if (version === modelVersion) error.value = reason instanceof Error ? reason.message : t('Unable to load AI models.') }
}
onMounted(() => perform(async () => {
  context.value = await getMotivationLetter(props.applicationId)
  body.value = context.value.body
  try {
    connections.value = await getAIConnections()
    provider.value = connections.value.chatgpt.can_use ? 'chatgpt' : 'claude'
    if (connections.value.chatgpt.can_use || connections.value.claude.connected) await loadModels()
  } catch { error.value = t('Unable to load AI connections. You can still edit and save a letter.') }
}))
function changed() { saved.value = null; preview.value = null }
function generate() {
  return perform(async () => {
    preview.value = null
    preview.value = await generateMotivationLetter(props.applicationId, { provider: provider.value, model: model.value, body: body.value, language: language.value, instructions: instructions.value })
  })
}
function applyPreview() {
  if (!preview.value) return
  body.value = preview.value.body; expectedContext.value = preview.value.expected_context
  preview.value = null; saved.value = null
}
function save(format: 'txt' | 'pdf') {
  return perform(async () => {
    saved.value = await saveMotivationLetter(props.applicationId, body.value, format, expectedContext.value)
    // Saving adds new evidence, so a later save must use a fresh context.
    expectedContext.value = undefined
    notice.value = t('Motivation letter attached. Previous versions are preserved.'); emit('changed')
  })
}
function copy() {
  return perform(async () => {
    const result = await renderMotivationLetter(props.applicationId, body.value)
    try { await navigator.clipboard.writeText(result.body); notice.value = t('Motivation letter copied.') }
    catch { body.value = result.body; notice.value = t('Select and copy the letter text in the editor.'); }
  })
}
function loadAttachment() {
  return perform(async () => {
    const result = await readMotivationLetter(props.applicationId, selected.value)
    body.value = result.body; expectedContext.value = undefined; changed()
  })
}
</script>

<template>
  <section class="letter-editor" :aria-label="t('Motivation letter editor')" :aria-busy="busy">
    <p>{{ t('Optional: start with the shared template, edit your letter, or generate a tailored draft using your CV and saved job details.') }}</p>
    <p v-if="error" class="at-message error" role="alert">{{ errorText(error) }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <template v-if="context">
      <TemplateField v-model="body" :label="t('Motivation letter')" :variables="context.variables" :rows="14" :disabled="busy" @update:model-value="changed" />
      <div class="actions">
        <Button type="button" :disabled="busy || !body.trim()" @click="copy">{{ t('Copy letter') }}</Button>
        <Button type="button" :disabled="busy || !body.trim()" @click="save('txt')">{{ t('Attach as TXT') }}</Button>
        <Button type="button" :disabled="busy || !body.trim()" @click="save('pdf')">{{ t('Attach as PDF') }}</Button>
        <a v-if="saved" :href="documentContentUrl(applicationId, saved.id)">{{ t('Download') }} {{ saved.filename }}</a>
      </div>
      <p>{{ t('Review the text and replace any guidance in square brackets before using it. Each save attaches a new version.') }}</p>
      <details><summary>{{ t('Load an attached letter') }}</summary>
        <p>{{ t('Loading replaces the text currently in this editor. Copy any unsaved edits first.') }}</p>
        <label>{{ t('Attached letter') }}<select v-model="selected" :disabled="busy"><option value="">{{ t('Choose a letter') }}</option><option v-for="document in documents.filter(d => d.type === 'COVER_LETTER' && d.storage_path)" :key="document.id" :value="document.id">{{ document.filename }} · {{ new Date(document.created_at).toLocaleString() }}</option></select></label>
        <Button type="button" :disabled="busy || !selected" @click="loadAttachment">{{ t('Load letter') }}</Button>
      </details>
      <details><summary>{{ t('Generate a motivation letter with AI') }}</summary>
        <p>{{ t('Generating shares your saved application, notes, readable CVs and letters with the chosen AI provider. Review the draft before attaching it. Linked postings are not fetched automatically.') }}</p>
        <label>{{ t('Letter language') }}<input v-model="language" :disabled="busy" maxlength="80" :placeholder="t('Match the job posting')" /></label>
        <p>{{ t('Leave language empty to use the application language or match the job posting, with your saved language as fallback.') }}</p>
        <label>{{ t('Instructions for this letter') }}<textarea v-model="instructions" :disabled="busy" rows="3" maxlength="12000" /></label>
        <template v-if="connections && (connections.chatgpt.can_use || connections.claude.connected)">
          <label>{{ t('AI provider') }}<select v-model="provider" :disabled="busy" @change="loadModels"><option v-if="connections.chatgpt.can_use" value="chatgpt">ChatGPT</option><option v-if="connections.claude.connected" value="claude">Claude</option></select></label>
          <label>{{ t('AI model') }}<select v-model="model" :disabled="busy"><option v-for="entry in models" :key="entry.id" :value="entry.id">{{ entry.name }}</option></select></label>
          <Button type="button" :disabled="busy || !model" @click="generate">{{ busy ? t('Working…') : t('Generate letter') }}</Button>
        </template>
        <p v-else><a href="#/settings?tab=connections">{{ t('Connect ChatGPT or Claude in Settings') }}</a></p>
        <div v-if="preview" class="preview"><h4>{{ t('Review generated letter') }}</h4><pre>{{ preview.body }}</pre><Button type="button" :disabled="busy" @click="applyPreview">{{ t('Use generated letter') }}</Button><Button type="button" severity="secondary" @click="preview = null">{{ t('Discard preview') }}</Button></div>
      </details>
      <p><a href="#/settings?tab=followups">{{ t('Edit the shared motivation letter template in Settings') }}</a></p>
    </template>
  </section>
</template>

<style scoped>
.letter-editor{padding:12px 0}.actions{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:14px 0}label{display:block;font-weight:600;margin:12px 0}select,input,textarea{display:block;width:100%;box-sizing:border-box;margin-top:6px;padding:10px;font:inherit;color:var(--at-text);background:var(--at-surface);border:1px solid var(--at-border);border-radius:5px}summary{cursor:pointer;font-weight:600;padding:12px 0}p{line-height:1.6;color:var(--at-text-muted)}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;line-height:1.6}.preview{border:1px solid var(--at-border);padding:16px;margin-top:16px}
</style>
