<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import Button from 'primevue/button'
import { t, errorText } from '../../i18n'
import { getAIConnections, getAIModels, type AIConnections, type AIProvider } from '../../aiConnections'
import { generateFollowUp, importFollowUpAIResult, type GeneratedFollowUp } from '../../api'

const props = defineProps<{ applicationId: string; followupId: string; revision: number; libraryDocumentIds?: string[]; instructions: string; disabled?: boolean }>()
const emit = defineEmits<{ changed: []; 'update:instructions': [value: string] }>()
const connections = ref<AIConnections | null>(null)
const provider = ref<AIProvider>('chatgpt')
const models = ref<{ id: string; name: string }[]>([])
const model = ref('')
const preview = ref<GeneratedFollowUp | null>(null)
const busy = ref(false)
const error = ref('')
let generation = 0

async function loadModels() {
  const current = ++generation
  models.value = []; model.value = ''; error.value = ''
  const available = provider.value === 'chatgpt' ? connections.value?.chatgpt.can_use : connections.value?.claude.connected
  if (!available) return
  try {
    const result = await getAIModels(provider.value)
    if (current === generation) { models.value = result; model.value = result[0]?.id ?? '' }
  } catch (reason) { if (current === generation) error.value = reason instanceof Error ? reason.message : t('Unable to load AI models.') }
}
onMounted(async () => {
  try {
    connections.value = await getAIConnections()
    provider.value = connections.value.chatgpt.can_use ? 'chatgpt' : 'claude'
    await loadModels()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to load AI connections.') }
})
watch(() => [props.applicationId, props.followupId, props.revision, props.libraryDocumentIds, props.instructions], () => { preview.value = null })
async function generate() {
  if (busy.value || props.disabled || !model.value) return
  busy.value = true; error.value = ''; preview.value = null
  const app = props.applicationId, id = props.followupId, revision = props.revision
  const documents = props.libraryDocumentIds, prompt = props.instructions
  try {
    const result = await generateFollowUp(app, id, provider.value, model.value, revision, documents, prompt)
    if (props.applicationId !== app || props.followupId !== id || props.revision !== revision || props.disabled) throw new Error(t('The message changed. Reload it before generating.'))
    if (props.instructions !== prompt) throw new Error(t('Instructions changed. Generate again with the current instructions.'))
    if (props.libraryDocumentIds !== documents) throw new Error(t('Document selection changed. Generate again with the current selection.'))
    preview.value = result
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to generate a follow-up.') }
  finally { busy.value = false }
}
async function apply() {
  if (busy.value || props.disabled || !preview.value) return
  busy.value = true; error.value = ''
  try {
    const result = preview.value
    await importFollowUpAIResult(props.applicationId, props.followupId, { operation_id: result.operation_id,
      expected_revision: result.expected_revision, status: 'revised_message', subject: result.subject,
      body: result.body, agent_name: result.provider === 'chatgpt' ? 'ChatGPT' : 'Claude',
      ...(result.library_document_ids ? { library_document_ids: result.library_document_ids } : {}) })
    preview.value = null; emit('changed')
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to apply the generated message.') }
  finally { busy.value = false }
}
</script>

<template>
  <section class="generate" :aria-busy="busy">
    <h4>{{ t('Generate a tailored follow-up') }}</h4>
    <p>{{ t('Generating sends the saved application, notes, prepared message, readable CVs and letters, and linked Gmail messages when available to the chosen AI provider. Provider usage or API charges may apply. Review the result before applying it.') }}</p>
    <p>{{ t('Only saved job details are used. Linked postings and documents are not fetched automatically.') }}</p>
    <label>{{ t('Instructions for this refinement') }}<textarea :value="instructions" @input="emit('update:instructions', ($event.target as HTMLTextAreaElement).value)" rows="3" maxlength="12000" :disabled="busy" :placeholder="t('For example: mention my relevant Python experience and keep it under 100 words.')" /></label>
    <p>{{ t('These instructions apply only to this preview. Save edits to the message before generating.') }}</p>
    <p v-if="error" class="at-message error" role="alert">{{ errorText(error) }}</p>
    <template v-if="connections && (connections.chatgpt.can_use || connections.claude.connected)">
      <label>{{ t('AI provider') }}<select v-model="provider" :disabled="busy" @change="loadModels"><option v-if="connections.chatgpt.can_use" value="chatgpt">ChatGPT</option><option v-if="connections.claude.connected" value="claude">Claude</option></select></label>
      <label>{{ t('AI model') }}<select v-model="model" :disabled="busy || !models.length"><option v-for="entry in models" :key="entry.id" :value="entry.id">{{ entry.name }}</option></select></label>
      <div class="actions"><Button type="button" :disabled="busy || disabled || !model" @click="generate">{{ busy ? t('Working…') : t('Generate with AI') }}</Button><Button type="button" severity="secondary" :disabled="busy" @click="loadModels">{{ t('Refresh models') }}</Button></div>
    </template>
    <p v-else-if="connections">{{ t('Connect ChatGPT or Claude in Settings to generate a follow-up.') }} <a href="#/settings?tab=connections">{{ t('AI connections') }}</a></p>
    <p v-else-if="!error">{{ t('Loading AI connections…') }}</p>
    <div v-if="preview" class="preview">
      <h4>{{ t('Review generated message') }}</h4>
      <p v-if="preview.email_evidence === 'partial'">{{ t('Some linked emails could not be read; review the message with that limitation in mind.') }}</p>
      <p v-else-if="preview.email_count">{{ t('Linked emails used: {p0}', { p0: preview.email_count }) }}</p>
      <p v-else>{{ t('No linked email text was used.') }}</p>
      <label>{{ t('Follow-up subject') }}<textarea v-model="preview.subject" rows="2" maxlength="3000" /></label>
      <label>{{ t('Follow-up message') }}<textarea v-model="preview.body" rows="8" maxlength="50000" /></label>
      <div class="actions"><Button type="button" :disabled="busy || disabled || !preview.subject.trim() || !preview.body.trim()" @click="apply">{{ t('Apply generated message') }}</Button><Button type="button" severity="secondary" :disabled="busy" @click="preview = null">{{ t('Discard preview') }}</Button></div>
    </div>
  </section>
</template>

<style scoped>
.generate{border:1px solid var(--at-border);border-radius:6px;padding:16px;margin:16px 0}label{display:block;font-weight:600;margin:12px 0}select,textarea{display:block;width:100%;box-sizing:border-box;margin-top:6px;padding:8px;font:inherit;color:var(--at-text);background:var(--at-surface);border:1px solid var(--at-border);border-radius:5px}.actions{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0}.preview{border-top:1px solid var(--at-border)}
</style>
