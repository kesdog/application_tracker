<script setup lang="ts">
import { t, errorText, messageText } from '../../i18n'
import { onBeforeUnmount, ref } from 'vue'
import { GoogleAuthorization, loadGoogleOAuth } from '../../phone/core/auth'
import { GoogleDriveTransport } from '../../phone/core/drive'
import { verifyCrossClient } from '../../phone/core/compatibility'
import { syncClient } from '../../syncClient'
const props = defineProps<{ accountEmail?: string | null }>()
const clientId = ref(import.meta.env.VITE_PHONE_GOOGLE_CLIENT_ID || '')
const busy = ref(false), ready = ref(false), preparing = ref(false), stage = ref(''), notice = ref(''), error = ref('')
let attempt = 0, active: GoogleAuthorization | undefined
async function prepare() {
  if (ready.value || preparing.value) return
  preparing.value = true; error.value = ''
  try { await loadGoogleOAuth(); ready.value = true }
  catch (reason) { error.value = reason instanceof Error ? reason.message : 'Google sign-in could not load.' }
  finally { preparing.value = false }
}
function opened(event: Event) {
  // Load the optional Google SDK only after the person opens this section.
  if ((event.target as HTMLDetailsElement).open) void prepare()
}
function cancel() {
  attempt++; active?.clear(); active = undefined; busy.value = false; stage.value = ''
  error.value = 'Google sign-in cancelled. Close the Google popup, then retry.'
}
async function verify(resumeExisting = false) {
  const current = ++attempt
  busy.value = true; stage.value = 'Waiting for Google sign-in. Choose the desktop account in the popup.'; notice.value = ''; error.value = ''
  const auth = new GoogleAuthorization(clientId.value.trim()); active = auth
  try {
    await auth.connect(resumeExisting ? { prompt: '', ...(props.accountEmail ? { loginHint: props.accountEmail } : {}) } : undefined)
    // A cancelled or older popup must never start a probe or replace a newer result.
    if (current !== attempt) return
    stage.value = 'Checking encrypted file visibility and change feeds through both Google clients…'
    await verifyCrossClient(clientId.value.trim(), auth, new GoogleDriveTransport(auth), syncClient)
    if (current === attempt) notice.value = 'Verified live: both OAuth clients discovered, decrypted and observed each other’s encrypted probe through the change feed. Disposable probe files were cleaned up.'
  } catch (reason) { if (current === attempt) error.value = reason instanceof Error ? reason.message : 'Live compatibility check failed.' }
  finally { auth.clear(); if (current === attempt) { active = undefined; busy.value = false; stage.value = '' } }
}
onBeforeUnmount(() => { attempt++; active?.clear(); active = undefined })
</script>
<template>
  <details class="phone-check" @toggle="opened"><summary>{{ t('Verify the phone Google client') }}</summary>
    <p>{{ t('Use a separate Web OAuth client in the desktop client’s Google Cloud project. Add this page’s origin to its allowed JavaScript origins, then authorize the same Google account. Both clients need Drive app-data permission.') }}</p>
    <form @submit.prevent="verify()"><label>{{ t('Phone Web OAuth public client ID') }} <input v-model="clientId" :disabled="busy" required autocomplete="off" spellcheck="false" /></label><div class="actions"><button :disabled="busy || !ready || !clientId.trim()">{{ preparing ? t('Preparing Google sign-in…') : busy ? t('Checking live Google access…') : t('Connect phone client and verify both directions') }}</button><button v-if="busy && stage.startsWith('Waiting')" type="button" @click="cancel">{{ t('Cancel sign-in') }}</button></div></form>
    <p v-if="busy" role="status">{{ messageText(stage) }}</p>
    <button v-if="!ready && error" type="button" :disabled="preparing" @click="prepare">{{ t('Retry Google setup') }}</button>
    <p>{{ t('Only empty encrypted test batches are exchanged. Workspace data, recovery exports and desktop tokens are not transferred.') }}</p>
    <p v-if="notice" role="status">{{ messageText(notice) }}</p><p v-if="error" role="alert">{{ errorText(error) }}</p>
    <div class="actions"><button v-if="ready && !busy && clientId.trim()" type="button" @click="verify(true)">{{ t('Use existing Google sign-in') }}</button>
    <a href="/phone/" target="_blank" rel="noopener">{{ t('Open the independent phone app') }}</a></div>
  </details>
</template>
<style scoped>.phone-check{margin:16px 0}p{line-height:1.6}label{display:block}input{display:block;box-sizing:border-box;width:100%;max-width:38em;padding:10px;margin:8px 0;border:1px solid var(--at-border);border-radius:6px}button{padding:10px;min-height:44px;max-width:100%;white-space:normal;overflow-wrap:anywhere}.actions{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin-block:20px}a{overflow-wrap:anywhere;min-height:44px;display:inline-flex;align-items:center}</style>
