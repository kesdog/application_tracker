<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import TemplateField from '../components/shared/TemplateField.vue'
import { t, errorText } from '../i18n'
import type { RecordState } from './core/storage'
import { PhoneLetterSync, standard64, type LetterObject } from './core/letterSync'
import { cleanLetterText, exportLetter, letterPdf, readAttachedLetter, uploadLetter } from './letterFiles'
import { generatePhoneLetter, phoneAIModels, type PhoneAISettings } from './letterAi'

const props = defineProps<{ engine: PhoneLetterSync; applications: RecordState[]; localOnly: boolean; version: number }>()
const emit = defineEmits<{ changed: [] }>()
const applicationId = ref(''), body = ref(''), language = ref(''), instructions = ref(''), additionalCV = ref('')
const files = ref<LetterObject[]>([]), contexts = ref<LetterObject[]>([])
const busy = ref(false), error = ref(''), notice = ref(''), preview = ref('')
const provider = ref<'chatgpt' | 'claude'>('chatgpt'), model = ref(''), apiKey = ref(''), models = ref<string[]>([])
const profile = computed(() => contexts.value.filter(item => item.kind === 'letter_template').sort((a, b) => String(b.payload.created_at).localeCompare(String(a.payload.created_at)) || b.id.localeCompare(a.id))[0]?.payload)
const application = computed(() => props.applications.find(row => row.entityId === applicationId.value))
const context = computed(() => contexts.value.filter(item => item.kind === 'letter_context' && item.payload.application_id === applicationId.value).sort((a, b) => String(b.payload.created_at).localeCompare(String(a.payload.created_at)) || b.id.localeCompare(a.id))[0]?.payload)
const attached = computed(() => files.value.filter(item => item.payload.application_id === applicationId.value).sort((a, b) => String(b.payload.created_at).localeCompare(String(a.payload.created_at))))
const variables = [
  { key: 'company_name', label: 'Company', group: 'Application', aliases: [] },
  { key: 'position_name', label: 'Job title', group: 'Application', aliases: [] },
  { key: 'date_applied', label: 'Date applied', group: 'Application', aliases: [] },
  { key: 'signature', label: 'Signature', group: 'Preferences', aliases: [] },
]
const fallback = 'Dear hiring team,\n\nI am applying for the {position_name} position at {company_name}.\n\n[Explain why this role interests you and connect its requirements to experience supported by your CV.]\n\nThank you for considering my application. I would welcome the opportunity to discuss my suitability.\n\nKind regards,\n{signature}'
async function load() {
  [files.value, contexts.value] = await Promise.all([props.engine.list(), props.engine.contexts()])
  if (!applicationId.value) applicationId.value = props.applications[0]?.entityId ?? ''
}
async function perform(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true; error.value = ''; notice.value = ''
  try { await action() } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to prepare the motivation letter.') }
  finally { busy.value = false }
}
function render(text: string) {
  const values: Record<string, unknown> = { ...application.value?.state, ...context.value?.application,
    company_name: application.value?.state.company, position_name: application.value?.state.job_title,
    signature: profile.value?.signature ?? '', language: language.value || context.value?.application.language || profile.value?.language || '', tone: profile.value?.tone ?? '' }
  const missing = new Set<string>()
  const rendered = text.replace(/\{([^{}\n]+)\}/g, (tag, name: string) => {
    const value = values[name.trim()]
    if (value === undefined || value === null || !String(value).trim()) { missing.add(name.trim()); return tag }
    return String(value)
  })
  if (missing.size) throw new Error(t('Fill or remove these variables first: {p0}', { p0: [...missing].join(', ') }))
  return cleanLetterText(rendered)
}
function useTemplate() {
  body.value = String(profile.value?.template || fallback).replaceAll('{company_name}', String(application.value?.state.company ?? '')).replaceAll('{position_name}', String(application.value?.state.job_title ?? ''))
  if (profile.value?.signature) body.value = body.value.replaceAll('{signature}', profile.value.signature)
  preview.value = ''
}
function attach(format: 'txt' | 'pdf') { return perform(async () => {
  const text = render(body.value), raw = format === 'pdf' ? await letterPdf(text) : new TextEncoder().encode(text)
  await props.engine.attach({ application_id: applicationId.value, filename: 'motivation-letter.' + format,
    content_base64: standard64(raw), created_at: new Date().toISOString() })
  await load(); notice.value = t('Saved on this phone. Paired workspaces upload encrypted letters on the next sync.'); emit('changed')
}) }
function upload(event: Event) { const input = event.target as HTMLInputElement, file = input.files?.[0]; if (!file) return
  return perform(async () => {
    const result = await uploadLetter(file)
    await props.engine.attach({ application_id: applicationId.value, filename: result.filename, content_base64: result.content_base64, created_at: new Date().toISOString() })
    body.value = result.text; input.value = ''; await load(); emit('changed'); notice.value = t('Letter sanitized and attached on this phone.')
  })
}
function copy() { return perform(async () => { const text = render(body.value)
  try { await navigator.clipboard.writeText(text); notice.value = t('Motivation letter copied.') }
  catch { body.value = text; notice.value = t('Select and copy the letter text in the editor.') }
}) }
function download(format: 'txt' | 'pdf') { return perform(async () => { await exportLetter(render(body.value), format) }) }
function open(item: LetterObject) { return perform(async () => { body.value = await readAttachedLetter(item.payload as any); preview.value = '' }) }
async function settings(): Promise<PhoneAISettings> {
  const saved = await props.engine.preferences<PhoneAISettings>()
  return { provider: provider.value, model: model.value, apiKey: apiKey.value.trim() || (saved?.provider === provider.value ? saved.apiKey : '') }
}
function saveConnection() { return perform(async () => {
  const value = await settings()
  if (!value.apiKey) throw new Error(t('Enter a provider API key on this phone.'))
  await props.engine.savePreferences(value); apiKey.value = ''; notice.value = t('AI connection saved in this phone’s encrypted vault.')
}) }
function loadModels() { return perform(async () => { models.value = await phoneAIModels(await settings()); if (!model.value) model.value = models.value[0] ?? '' }) }
function generate() { return perform(async () => {
  preview.value = await generatePhoneLetter(await settings(), { application: { ...application.value?.state, ...context.value?.application },
    template: profile.value?.template || fallback, prepared_message: body.value,
    preferences: { signature: profile.value?.signature ?? '', language: profile.value?.language ?? '', tone: profile.value?.tone ?? '' },
    language_override: language.value, refinement_instructions: instructions.value,
    resume: profile.value?.resume ?? '', documents: context.value?.documents ?? [], additional_cv_evidence: additionalCV.value })
}) }
watch(applicationId, () => { body.value = ''; preview.value = ''; notice.value = '' })
watch([body, language, instructions, additionalCV, provider, model], () => { preview.value = '' })
watch(() => props.version, () => { void load().catch(() => {}) })
onMounted(() => perform(async () => { await load(); const saved = await props.engine.preferences<PhoneAISettings>(); if (saved) { provider.value = saved.provider; model.value = saved.model } }))
</script>

<template>
  <section :aria-label="t('Motivation letters')" :aria-busy="busy">
    <h2>{{ t('Motivation letters') }}</h2>
    <p v-if="localOnly">{{ t('Letters stay in this encrypted local workspace. Google storage requires a paired Google workspace.') }}</p>
    <p v-else>{{ t('Letters, shared templates and CV/job evidence synchronize encrypted in your Google Drive app-data folder. AI API keys stay only in this phone’s encrypted vault.') }}</p>
    <p v-if="error" class="error" role="alert">{{ errorText(error) }}</p><p v-if="notice" role="status">{{ notice }}</p>
    <label>{{ t('Application') }}<select v-model="applicationId" :disabled="busy"><option value="">{{ t('Choose an application') }}</option><option v-for="row in applications" :key="row.entityId" :value="row.entityId">{{ row.state.company }} · {{ row.state.job_title }}</option></select></label>
    <p>{{ t('Changing application clears the current letter editor. Copy unsaved text first.') }}</p>
    <fieldset v-if="applicationId" :disabled="busy">
      <button type="button" @click="useTemplate">{{ t('Use shared template') }}</button>
      <label>{{ t('Upload a motivation letter') }}<input type="file" accept=".pdf,.txt" @change="upload" /></label>
      <p>{{ t('Motivation letters: PDF or UTF-8 TXT, up to 2 MiB. PDFs need readable text and are rebuilt without active content or the original layout. Image-only PDFs are not supported.') }}</p>
      <TemplateField v-model="body" :label="t('Motivation letter')" :variables="variables" :rows="12" :disabled="busy" />
      <div class="actions"><button type="button" :disabled="!body.trim()" @click="copy">{{ t('Copy letter') }}</button><button type="button" :disabled="!body.trim()" @click="attach('txt')">{{ t('Attach as TXT') }}</button><button type="button" :disabled="!body.trim()" @click="attach('pdf')">{{ t('Attach as PDF') }}</button><button type="button" :disabled="!body.trim()" @click="download('txt')">{{ t('Export TXT') }}</button><button type="button" :disabled="!body.trim()" @click="download('pdf')">{{ t('Export PDF') }}</button></div>
      <p>{{ t('Review the text and replace any guidance in square brackets before using it. Each save attaches a new version.') }}</p>
      <details><summary>{{ t('Generate a motivation letter with AI') }}</summary>
        <p>{{ t('Generate directly on this phone using a provider API key. The selected application, CV evidence and current letter are shared with that provider. API usage may incur charges. Review the result before attaching it.') }}</p>
        <label>{{ t('AI provider') }}<select v-model="provider"><option value="chatgpt">OpenAI / ChatGPT</option><option value="claude">Claude</option></select></label>
        <label>{{ t('Provider API key on this phone') }}<input v-model="apiKey" type="password" autocomplete="off" maxlength="4000" /></label>
        <button type="button" @click="saveConnection">{{ t('Save phone AI connection') }}</button><button type="button" @click="loadModels">{{ t('Refresh models') }}</button>
        <label>{{ t('AI model') }}<input v-model="model" list="phone-letter-models" maxlength="200" /><datalist id="phone-letter-models"><option v-for="id in models" :key="id" :value="id" /></datalist></label>
        <label>{{ t('Letter language') }}<input v-model="language" maxlength="80" :placeholder="t('Match the job posting')" /></label>
        <label>{{ t('Instructions for this letter') }}<textarea v-model="instructions" rows="3" maxlength="12000" /></label>
        <label>{{ t('Additional CV details for this draft') }}<textarea v-model="additionalCV" rows="4" maxlength="20000" /></label>
        <button type="button" :disabled="!model" @click="generate">{{ busy ? t('Working…') : t('Generate letter') }}</button>
        <div v-if="preview"><h3>{{ t('Review generated letter') }}</h3><pre>{{ preview }}</pre><button type="button" @click="body = preview; preview = ''">{{ t('Use generated letter') }}</button><button type="button" @click="preview = ''">{{ t('Discard preview') }}</button></div>
      </details>
      <h3>{{ t('Attached letters') }}</h3><ul><li v-for="item in attached" :key="item.id"><button type="button" @click="open(item)">{{ item.payload.filename }} · {{ new Date(item.payload.created_at).toLocaleString() }}</button></li></ul>
    </fieldset>
  </section>
</template>

<style scoped>
fieldset{border:0;padding:0;min-width:0}pre{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.6}summary{cursor:pointer;font-weight:600;padding:12px 0}li{margin:8px 0}p{line-height:1.5}.actions{display:flex;flex-wrap:wrap;gap:8px}
</style>
