<script setup lang="ts">
import { onMounted, ref } from 'vue'
import Button from 'primevue/button'
import { t } from '../i18n'
import SyncSettings from '../components/sync/SyncSettings.vue'
import SyncDiagnostics from './SyncDiagnostics.vue'

const props = defineProps<{ onboarding?: boolean }>()
const account = ref<{ connected: boolean; email: string | null }>({ connected: false, email: null })
const busy = ref(false), error = ref('')
async function setupSync() {
  const setup = await fetch('/api/android/google/setup-sync', { method: 'POST' })
  if (!setup.ok) { const failure = await setup.json(); throw new Error(failure.detail || t('Sync failed.')) }
  window.dispatchEvent(new Event('tracker:android-sync-changed'))
}
async function retrySync() {
  busy.value = true; error.value = ''
  try { await setupSync() }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t('Sync failed.') }
  finally { busy.value = false }
}
async function call(action: 'status' | 'connect' | 'disconnect') {
  busy.value = true; error.value = ''
  try {
    const response = await fetch('/api/android/google/' + action, { method: action === 'status' ? 'GET' : 'POST' })
    const result = await response.json()
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : t('Google connection failed.'))
    account.value = result
    if (action === 'connect' && result.connected) {
      await setupSync()
      window.dispatchEvent(new Event('tracker:android-google-connected'))
    }
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Google connection failed.') }
  finally { busy.value = false }
}
onMounted(() => call('status'))
</script>

<template>
  <section class="android-google" :aria-label="t('Google account · optional')">
    <h3>{{ t('Google account · optional') }}</h3>
    <p>{{ t('Connect Google Drive to synchronize your tracker. Local tracking works without Google.') }}</p>
    <p v-if="account.email">{{ t('Connected as') }} {{ account.email }}</p>
    <Button type="button" :disabled="busy" @click="call('connect')">{{ account.connected ? t('Reconnect Google') : t('Connect Google Drive') }}</Button>
    <Button v-if="account.connected" type="button" severity="secondary" :disabled="busy" @click="call('disconnect')">{{ t('Disconnect') }}</Button>
    <p v-if="error" role="alert" class="at-message error">{{ error }}</p>
    <Button v-if="error && account.connected" type="button" :disabled="busy" @click="retrySync">{{ t('Try sync again') }}</Button>
    <SyncDiagnostics />
    <SyncSettings v-if="!props.onboarding" :drive-ready="account.connected" :account-email="account.email" />
  </section>
</template>

<style scoped>
.android-google { padding:20px; margin:20px 0; border:1px solid var(--at-border); border-radius:8px; background:var(--at-surface); }
.android-google p { line-height:1.5; color:var(--at-text-muted); overflow-wrap:anywhere; }
.android-google :deep(.p-button) { margin:4px 8px 4px 0; }
@media(max-width:600px) { .android-google { padding:16px; } }
</style>
