<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import Button from 'primevue/button'
import { t, errorText } from '../../i18n'
import { getAIConnections, getAIModels, type AIConnections, type AIProvider } from '../../aiConnections'
import { generateFollowUpTemplate } from '../../api'

const props = defineProps<{ subject: string; body: string; language: string; tone: string; instructions: string }>()
const emit = defineEmits<{ apply: [value: { subject: string; body: string }] }>()
const connections = ref<AIConnections | null>(null)
const provider = ref<AIProvider>('chatgpt')
const models = ref<{ id: string; name: string }[]>([])
const model = ref('')
const busy = ref(false)
const error = ref('')
const preview = ref<{ subject: string; body: string } | null>(null)
const source = computed(() => JSON.stringify([props.subject, props.body, props.language, props.tone, props.instructions]))
let modelsVersion = 0
watch(source, () => { preview.value = null })
async function loadModels() {
  const version = ++modelsVersion
  models.value = []; model.value = ''; error.value = ''
  try {
    const result = await getAIModels(provider.value)
    if (version === modelsVersion) { models.value = result; model.value = result[0]?.id ?? '' }
  } catch (reason) { if (version === modelsVersion) error.value = reason instanceof Error ? reason.message : t('Unable to load AI models.') }
}
onMounted(async () => {
  try {
    connections.value = await getAIConnections()
    provider.value = connections.value.chatgpt.can_use ? 'chatgpt' : 'claude'
    if (connections.value.chatgpt.can_use || connections.value.claude.connected) await loadModels()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to load AI connections.') }
})
async function generate() {
  if (busy.value || !model.value) return
  busy.value = true; error.value = ''; preview.value = null
  const snapshot = source.value
  try {
    const result = await generateFollowUpTemplate({ provider: provider.value, model: model.value, subject: props.subject, body: props.body, language: props.language, tone: props.tone, instructions: props.instructions })
    if (source.value !== snapshot) throw new Error(t('The template changed. Generate again with the current text.'))
    preview.value = result
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Unable to generate a template.') }
  finally { busy.value = false }
}
function apply() {
  if (!preview.value || busy.value) return
  emit('apply', { ...preview.value }); preview.value = null
}
</script>
<template>
  <details class="template-ai"><summary>{{ t('Improve template with AI') }}</summary>
    <p>{{ t('The current template, preferences and readable General CV are sent to the chosen AI provider. Review the reusable result before applying and saving. Provider usage or API charges may apply.') }}</p>
    <p v-if="error" class="at-message error" role="alert">{{ errorText(error) }}</p>
    <template v-if="connections && (connections.chatgpt.can_use || connections.claude.connected)">
      <label>{{ t('AI provider') }}<select v-model="provider" :disabled="busy" @change="loadModels"><option v-if="connections.chatgpt.can_use" value="chatgpt">ChatGPT</option><option v-if="connections.claude.connected" value="claude">Claude</option></select></label>
      <label>{{ t('AI model') }}<select v-model="model" :disabled="busy || !models.length"><option v-for="entry in models" :key="entry.id" :value="entry.id">{{ entry.name }}</option></select></label>
      <Button type="button" :disabled="busy || !model || !subject.trim() || !body.trim()" @click="generate">{{ busy ? t('Working…') : t('Generate template with AI') }}</Button>
    </template>
    <p v-else-if="connections">{{ t('Connect ChatGPT or Claude in Settings to generate a follow-up.') }} <a href="#/settings?tab=connections">{{ t('AI connections') }}</a></p>
    <div v-if="preview"><h4>{{ t('Review generated template') }}</h4>
      <label>{{ t('Default subject template') }}<textarea v-model="preview.subject" rows="2" maxlength="3000" /></label>
      <label>{{ t('Default message template') }}<textarea v-model="preview.body" rows="8" maxlength="50000" /></label>
      <div class="actions"><Button type="button" :disabled="busy || !preview.subject.trim() || !preview.body.trim()" @click="apply">{{ t('Use template preview') }}</Button><Button type="button" severity="secondary" @click="preview = null">{{ t('Discard preview') }}</Button></div>
      <p>{{ t('Save general settings to keep these changes. Existing messages are unchanged.') }}</p>
    </div>
  </details>
</template>
<style scoped>
.template-ai{border:1px solid var(--at-border);border-radius:6px;padding:12px;margin:16px 0}.template-ai summary{cursor:pointer;font-weight:600}.template-ai label{display:block;margin:12px 0;font-weight:600}.template-ai select,.template-ai textarea{display:block;width:100%;box-sizing:border-box;margin-top:6px;padding:10px;font:inherit;color:var(--at-text);background:var(--at-surface);border:1px solid var(--at-border);border-radius:5px}.actions{display:flex;gap:10px;flex-wrap:wrap;margin:16px 0}
</style>
