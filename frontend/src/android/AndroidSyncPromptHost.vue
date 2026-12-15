<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import Dialog from 'primevue/dialog'
import { t } from '../i18n'
import { readPreference, writePreference } from '../settings/localPreferences'
import { syncClient } from '../syncClient'
import AndroidSyncOnboarding from './AndroidSyncOnboarding.vue'

const open = ref(false)
let disposed = false, checking = false
async function show() {
  if (disposed || open.value || checking || readPreference('application-tracker:android-sync-prompt:v1') === true) return
  checking = true
  try {
    const status = await syncClient.status()
    if (!disposed && (!status.initialized || status.recovery_required)) open.value = true
  } catch { if (!disposed) open.value = true }
  finally { checking = false }
}
function close() { open.value = false }
function dismiss(value: boolean) {
  if (!value) {
    writePreference('application-tracker:android-sync-prompt:v1', true)
    close()
  }
}
onMounted(async () => {
  window.addEventListener('tracker:android-google-connected', show)
  try {
    const response = await fetch('/api/android/google/status')
    if (response.ok && (await response.json()).connected) void show()
  } catch { /* Local use remains available if Google is offline. */ }
})
onUnmounted(() => { disposed = true; window.removeEventListener('tracker:android-google-connected', show) })
</script>

<template>
  <Dialog :visible="open" modal :header="t('Set up automatic sync')" :draggable="false" :closable="false" :close-on-escape="false" :dismissable-mask="false" :style="{ width: 'min(520px, calc(100vw - 32px))', maxHeight: 'calc(100dvh - 32px)' }" :pt="{ content: { style: 'min-height: 0; overflow-y: auto;' } }" @update:visible="dismiss">
    <AndroidSyncOnboarding v-if="open" @settled="close" />
  </Dialog>
</template>
