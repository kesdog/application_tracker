<script setup lang="ts">
import { ref } from 'vue'
import Button from 'primevue/button'
import { t } from '../i18n'

const report = ref(''), error = ref(''), copied = ref(false), busy = ref(false)
const text = ref<HTMLTextAreaElement | null>(null)
async function load() {
  if (busy.value) return
  busy.value = true; error.value = ''; copied.value = false
  try {
    const response = await fetch('/api/android/google/diagnostics')
    if (!response.ok) throw new Error(t('Could not load sync details.'))
    report.value = JSON.stringify(await response.json(), null, 2)
  } catch { error.value = t('Could not load sync details.') }
  finally { busy.value = false }
}
async function copy() {
  try { await navigator.clipboard.writeText(report.value); copied.value = true }
  catch { text.value?.focus(); text.value?.select(); error.value = t('Select and copy the report below.') }
}
</script>

<template>
  <details class="sync-details" @toggle="event => { if ((event.target as HTMLDetailsElement).open) load() }">
    <summary>{{ t('Sync details') }}</summary>
    <p>{{ t('This report contains sync steps and error codes, without your account, documents or messages.') }}</p>
    <p v-if="error" role="status">{{ error }}</p>
    <textarea v-if="report" ref="text" :value="report" readonly rows="8" :aria-label="t('Sync diagnostic report')" />
    <div><Button type="button" severity="secondary" :disabled="busy" @click="load">{{ t('Refresh') }}</Button><Button v-if="report" type="button" :disabled="busy" @click="copy">{{ copied ? t('Copied') : t('Copy report') }}</Button></div>
  </details>
</template>

<style scoped>
.sync-details{margin-top:20px;min-width:0}summary{cursor:pointer;min-height:44px;display:list-item;padding-block:10px;box-sizing:border-box}p{line-height:1.6}textarea{box-sizing:border-box;display:block;width:100%;margin-bottom:12px;padding:12px;color:var(--at-text);background:var(--at-surface);border:1px solid var(--at-border);border-radius:6px;resize:vertical;font:12px monospace}div{display:flex;flex-wrap:wrap;gap:12px}button{min-height:44px}
</style>
