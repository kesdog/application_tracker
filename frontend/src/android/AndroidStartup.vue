<script setup lang="ts">
import { onMounted, ref } from 'vue'
import Button from 'primevue/button'
import SyncDiagnostics from './SyncDiagnostics.vue'
import { t } from '../i18n'
import { readPreference, writePreference } from '../settings/localPreferences'

const emit = defineEmits<{ ready: [] }>()
const busy = ref(true), error = ref(''), loading = ref('Loading your app…')
const connected = ref(false), diagnostic = ref('')
const usedKey = 'application-tracker:android-started:v1'
async function call(action: string, method = 'POST') {
  const response = await fetch('/api/android/google/' + action, { method })
  const data = await response.json()
  if (!response.ok) {
    diagnostic.value = [data.step, data.code].filter(value => typeof value === 'string').join(' / ')
    throw new Error(data.detail || t('Google connection failed.'))
  }
  return data
}
function finish() { writePreference(usedKey, true); emit('ready') }
async function load() {
  loading.value = 'Loading and syncing your data…'
  const result = await call('setup-sync')
  if (result.returning) writePreference('application-tracker:welcome:v1', true)
  window.dispatchEvent(new Event('tracker:android-sync-changed'))
  finish()
}
async function connect() {
  busy.value = true; error.value = ''; loading.value = 'Connecting to Google…'
  try { const account = await call('connect'); connected.value = !!account.connected; await load() }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t('Google connection failed.') }
  finally { busy.value = false }
}
async function retry() {
  if (busy.value) return
  busy.value = true; error.value = ''; diagnostic.value = ''
  try { await load() }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t('Sync failed.') }
  finally { busy.value = false }
}
onMounted(async () => {
  // The backend owns the persisted workspace and background catch-up worker.
  // Returning users can open local records before Google/network calls finish.
  if (readPreference(usedKey) === true) { finish(); return }
  try {
    const account = await call('status', 'GET')
    connected.value = !!account.connected
    if (account.connected) await load()
    else if (readPreference(usedKey) === true) finish()
  } catch (reason) {
    if (readPreference(usedKey) === true && !connected.value) finish()
    else error.value = reason instanceof Error ? reason.message : t('Google connection failed.')
  } finally { busy.value = false }
})
</script>

<template>
  <main class="android-startup">
    <section>
      <h1>{{ t('Application Tracker') }}</h1>
      <p>{{ t('Sign in with Google to load your data and keep it in sync.') }}</p>
      <p v-if="busy" class="loading" role="status"><span class="spinner" aria-hidden="true" />{{ t(loading) }}</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="error && diagnostic">{{ t('Error code') }}: {{ diagnostic }}</p>
      <Button v-if="!busy && connected" type="button" @click="retry">{{ t('Try sync again') }}</Button>
      <Button v-if="!busy" type="button" :severity="connected ? 'secondary' : undefined" @click="connect">{{ connected ? t('Reconnect Google') : t('Continue with Google') }}</Button>
      <Button v-if="!busy" type="button" severity="secondary" text @click="finish">{{ t('Use offline') }}</Button>
      <SyncDiagnostics v-if="error" />
    </section>
  </main>
</template>

<style scoped>
.android-startup{min-height:100dvh;display:grid;place-items:center;padding:24px;box-sizing:border-box}section{width:min(100%,420px);box-sizing:border-box;padding:24px;border:1px solid var(--at-border);border-radius:12px;background:var(--at-surface)}p{line-height:1.6;overflow-wrap:anywhere}button{width:100%;min-height:48px;margin-top:12px}.loading{display:flex;align-items:center;gap:12px}.spinner{width:20px;height:20px;flex-shrink:0;border:2px solid var(--at-border);border-top-color:var(--at-primary);border-radius:50%;animation:spin 1s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.spinner{animation:none}}
</style>
