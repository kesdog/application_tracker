<script setup lang="ts">
import { onMounted, ref } from 'vue'
import Button from 'primevue/button'
import { t } from '../i18n'
import { readPreference, writePreference } from '../settings/localPreferences'
import { syncClient } from '../syncClient'

const emit = defineEmits<{ settled: [] }>()
const dismissedKey = 'application-tracker:android-sync-prompt:v1'
const checking = ref(true), busy = ref(false), found = ref<boolean | null>(null)
const error = ref(''), recoveryInput = ref(''), recoveryOutput = ref(''), paired = ref(false)

async function check() {
  checking.value = true; error.value = ''
  try {
    const status = await syncClient.status()
    if (status.initialized && !status.recovery_required) { emit('settled'); return }
    if (readPreference(dismissedKey) === true) { emit('settled'); return }
    const response = await fetch('/api/android/google/discover')
    if (!response.ok) throw new Error(t('Could not check Google Drive. Try again when online.'))
    const result = await response.json()
    if (typeof result.has_data !== 'boolean') throw new Error(t('Could not check Google Drive. Try again when online.'))
    found.value = result.has_data
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Could not check Google Drive. Try again when online.') }
  finally { checking.value = false }
}
function close() {
  recoveryInput.value = ''; recoveryOutput.value = ''
  writePreference(dismissedKey, true)
  if (paired.value) window.dispatchEvent(new Event('tracker:android-sync-changed'))
  emit('settled')
}
async function setup() {
  if (busy.value || found.value === null || (found.value && !recoveryInput.value.trim())) return
  busy.value = true; error.value = ''
  try {
    const result = await syncClient.initialize('Android', found.value ? recoveryInput.value.trim() : null)
    recoveryInput.value = ''
    paired.value = true
    if (!found.value) recoveryOutput.value = result.recovery_export
    const status = await syncClient.run()
    if (status.error) throw new Error(status.error)
    if (found.value) close()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Sync failed.') }
  finally { busy.value = false }
}
onMounted(check)
</script>

<template>
  <section class="android-sync-setup" :aria-label="t('Set up automatic sync')">
    <p v-if="checking" role="status">{{ t('Checking for tracker data in Google Drive…') }}</p>
    <template v-else-if="!paired && found !== null">
      <h4>{{ t('Set up automatic sync') }}</h4>
      <template v-if="found">
        <p>{{ t('Existing encrypted tracker data may be available in this Google account. Import it and keep supported records in sync?') }}</p>
        <p>{{ t('Enter the recovery export from your existing tracker to unlock it. Google sign-in alone cannot decrypt it.') }}</p>
        <label for="android-recovery">{{ t('Recovery export') }}</label>
        <input id="android-recovery" v-model="recoveryInput" type="password" autocomplete="off" spellcheck="false" />
      </template>
      <p v-else>{{ t('No existing tracker sync data was found. Start a new encrypted sync workspace for this phone?') }}</p>
      <p>{{ t('Application summaries, tasks, interviews and follow-up status sync automatically while the app is running. Documents, notes and message content are not yet synchronized.') }}</p>
      <div class="actions"><Button type="button" :disabled="busy || (found && !recoveryInput.trim())" @click="setup">{{ found ? t('Import and sync') : t('Start automatic sync') }}</Button><Button type="button" severity="secondary" :disabled="busy" @click="close">{{ t('Not now') }}</Button></div>
    </template>
    <template v-if="paired">
      <p>{{ t('Automatic sync is enabled. Keep the recovery export somewhere safe, separate from Google.') }}</p>
      <textarea v-if="recoveryOutput" :value="recoveryOutput" readonly rows="3" :aria-label="t('Recovery export')" />
      <Button type="button" :disabled="busy" @click="close">{{ t('Done') }}</Button>
    </template>
    <p v-if="busy" role="status">{{ t('Synchronizing…') }}</p>
    <p v-if="error" class="at-message error" role="alert">{{ error }}</p>
    <div v-if="error && !paired && found === null" class="actions"><Button type="button" severity="secondary" @click="check">{{ t('Try again') }}</Button><Button type="button" severity="secondary" @click="close">{{ t('Not now') }}</Button></div>
  </section>
</template>

<style scoped>
.android-sync-setup { margin-top:20px; padding:16px; border:1px solid var(--at-border); border-radius:8px; }
label { display:block; font-weight:600; } input,textarea { display:block; box-sizing:border-box; width:100%; margin:8px 0 16px; padding:12px; font:inherit; background:var(--at-surface); color:var(--at-text); border:1px solid var(--at-border); border-radius:6px; }
.actions { display:flex; flex-wrap:wrap; gap:8px; }
</style>
