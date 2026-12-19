<script setup lang="ts">
import { t, messageText, fieldLabel, errorText, intlLocale } from '../../i18n'

import { onMounted, onUnmounted, ref } from 'vue'
import Button from 'primevue/button'
import PhoneCompatibility from './PhoneCompatibility.vue'
import PhonePairingLink from './PhonePairingLink.vue'
import PersonalSyncSettings from './PersonalSyncSettings.vue'
import { syncClient, type SyncStatus, type SyncConflict, type CompactState } from '../../syncClient'
import { isAndroidWorkspace } from '../../android/nativeApi'

defineProps<{ driveReady: boolean; accountEmail?: string | null }>()
const status = ref<SyncStatus | null>(null)
const conflicts = ref<SyncConflict[]>([])
const choices = ref<Record<string, CompactState>>({})
const label = ref(isAndroidWorkspace() ? 'Android' : 'Desktop')
const pairing = ref('')
const recovery = ref('')
const consent = ref(false)
const confirmed = ref<Record<string, boolean>>({})
const busy = ref(false)
const progress = ref('')
const error = ref('')
const personal = ref<InstanceType<typeof PersonalSyncSettings> | null>(null)
async function load() {
  status.value = await syncClient.status()
  conflicts.value = status.value.conflicts ? await syncClient.conflicts() : []
  const nextChoices: Record<string, CompactState> = {}
  const nextConfirmed: Record<string, boolean> = {}
  for (const conflict of conflicts.value) {
    nextChoices[conflict.id] = choices.value[conflict.id] ?? { ...conflict.variants[0]?.state }
    nextConfirmed[conflict.id] = Boolean(choices.value[conflict.id] && confirmed.value[conflict.id])
  }
  choices.value = nextChoices; confirmed.value = nextConfirmed
}
async function perform(action: () => Promise<void>, label = 'Loading sync information…') {
  busy.value = true; error.value = ''; progress.value = label
  try { await action() } catch (reason) { error.value = reason instanceof Error ? reason.message : t("Sync failed.") }
  finally { busy.value = false; progress.value = '' }
}
function initialize() { return perform(async () => {
  if (!consent.value) return
  const result = await syncClient.initialize(label.value.trim(), pairing.value.trim() || null)
  recovery.value = result.recovery_export; pairing.value = ''; consent.value = false
  await load()
}) }
function run() { return perform(async () => { status.value = await syncClient.run(); await load(); await personal.value?.refresh() }, 'Synchronizing…') }
function setupAccount() { return perform(async () => {
  await syncClient.setupAccount(label.value.trim())
  await load()
  await personal.value?.refresh()
}, 'Synchronizing…') }
function resolve(conflict: SyncConflict) { return perform(async () => {
  if (!confirmed.value[conflict.id]) return
  await syncClient.resolve(conflict, choices.value[conflict.id]!)
  confirmed.value[conflict.id] = false
  await load()
}) }
function selectValue(conflict: SyncConflict, field: string, event: Event) {
  choices.value[conflict.id]![field] = JSON.parse((event.target as HTMLSelectElement).value)
  confirmed.value[conflict.id] = false
}
function formatTimestamp(value: string) { return new Date(value).toLocaleString(intlLocale.value) }
function valueLabel(field: string, value: unknown): string {
  if (value === null || value === undefined) return t('Empty')
  return ['status', 'outcome', 'channel', 'type', 'remote_policy', 'contract_type'].includes(field) ? messageText(String(value)) : String(value)
}
function syncChanged() { void perform(load) }
onMounted(() => { void perform(load); window.addEventListener('tracker:android-sync-changed', syncChanged) })
onUnmounted(() => window.removeEventListener('tracker:android-sync-changed', syncChanged))
</script>

<template>
  <section class="sync-panel" aria-labelledby="compact-sync-title">
    <h3 id="compact-sync-title">{{ t("Encrypted compact sync") }}</h3>
    <p v-if="busy" class="sync-progress" role="status" aria-live="polite"><span class="sync-spinner" aria-hidden="true" />{{ t(progress) }}</p>
    <PhonePairingLink v-if="!isAndroidWorkspace()" :drive-ready="driveReady" :account-email="accountEmail" @prepared="status = $event" />
    <details><summary>{{ t('About encrypted sync') }}</summary>
      <p>{{ t('Applications, tasks, interviews, follow-up state, CVs, contacts and shared templates sync automatically when Google is connected. Motivation letters and their generation evidence also sync encrypted. Notes, follow-up message bodies and credentials stay local.') }}</p>
      <p>{{ t('Uploaded changes reach another device when it checks Drive. Pair the independent phone app using your saved recovery export. Compact sync does not replace portable backups; journal deletion is disabled.') }}</p>
      <p v-if="!isAndroidWorkspace()"><a href="/phone/" target="_blank" rel="noopener">{{ t('Open the independent phone app') }}</a></p>
    </details>
    <p v-if="!driveReady">{{ t("Connect Google with Drive app data permission to enable sync.") }}</p>
    <div v-if="!isAndroidWorkspace() && status && (!status.initialized || status.recovery_required)">
      <p>{{ t('Load your existing Google workspace, including files added on your phone.') }}</p>
      <Button type="button" :disabled="busy || !driveReady || !label.trim()" @click="setupAccount">{{ t('Connect and sync this workspace') }}</Button>
    </div>
    <p v-if="isAndroidWorkspace() && status && !status.initialized">{{ t('Sign in with Google to load your data and keep it in sync.') }}</p>
    <details v-if="!isAndroidWorkspace() && status && (!status.initialized || status.recovery_required)"><summary>{{ t('Advanced setup and recovery') }}</summary>
    <form @submit.prevent="initialize">
      <p v-if="isAndroidWorkspace()">{{ t('To connect to an existing tracker, paste its recovery export below. Otherwise, leave it empty to create a new sync workspace.') }}</p>
      <label>{{ t("Device name") }} <input v-model="label" maxlength="100" required /></label>
      <label>{{ t("Recovery export from an existing device (leave empty to create a workspace)") }}
        <input v-model="pairing" type="password" autocomplete="off" spellcheck="false" />
      </label>
      <label><input v-model="consent" type="checkbox" /> {{ t("Store compact encrypted sync files in my Google account.") }}</label>
      <Button type="submit" :disabled="busy || !driveReady || !consent || !label.trim()">{{ pairing ? t("Pair this device") : t("Initialize sync") }}</Button>
    </form></details>
    <div v-if="recovery" class="recovery" role="status">
      <p>{{ t("Save this recovery export somewhere safe and separate from Google. It is shown for this setup only. Losing every device and this export means losing access to encrypted sync data.") }}</p>
      <label>{{ t("Recovery export") }} <textarea :value="recovery" readonly rows="3" autocomplete="off" spellcheck="false" /></label>
      <Button type="button" severity="secondary" @click="recovery = ''">{{ t("I saved it — hide") }}</Button>
    </div>
    <template v-if="status?.initialized">
      <PersonalSyncSettings ref="personal" :drive-ready="driveReady && !status.recovery_required" @synced="load" />
      <p><strong>{{ status.label }}</strong> · {{ status.last_success ? t("Last completed check: {p0}", { p0: formatTimestamp(status.last_success) }) : t("No completed sync yet") }}</p>
      <p v-if="status.running" role="status">{{ t("Sync is running. Local edits remain saved; refresh this status to check progress.") }}</p>
      <p aria-live="polite">{{ status.pending_uploads }} {{ t("waiting to upload ·") }} {{ status.pending_downloads }} {{ t("remote changes awaiting application ·") }} {{ status.conflicts }} {{ t("records need review") }}</p>
      <details><summary>{{ t('Show sync diagnostics') }}</summary><p>{{ t('Compact sync Drive usage:') }} {{ ((status.remote_bytes ?? 0) / 1000000).toFixed(2) }} {{ t("MB ·") }} {{ status.remote_objects ?? 0 }} {{ t("observed files. Overall Google storage quota is unavailable.") }}</p></details>
      <p v-if="status.error" role="alert">{{ errorText(String((status.error) ?? '')) }}</p>
      <p v-for="warning in status.warnings" :key="warning" role="status">{{ messageText(warning) }}</p>
      <div class="actions"><Button type="button" :disabled="busy || !driveReady || status.recovery_required" @click="run">{{ t("Sync now") }}</Button>
      <Button type="button" severity="secondary" :disabled="busy" @click="perform(load)">{{ t("Refresh sync status") }}</Button></div>
      <details v-if="status.devices?.length"><summary>{{ t("Devices observed in this workspace") }}</summary>
        <p v-for="device in status.devices" :key="device.device_id">{{ device.device_id }} {{ t("· last seen") }} {{ formatTimestamp(device.last_seen) }}</p>
      </details>
      <article v-for="conflict in conflicts" :key="conflict.id" class="conflict">
        <h4>{{ t("Review") }} {{ conflict.record_key.split(':')[0] }} {{ t("conflict") }}</h4>
        <p>{{ conflict.record_key }} · {{ messageText(String((conflict.reason.replaceAll('_', ' ')) ?? '')) }}</p>
        <p>{{ t("Choose each final value. Status and outcome must agree. A resolution never sends mail or approves a message on this device.") }}</p>
        <details><summary>{{ t("Common ancestor and device proposals") }}</summary>
          <pre>{{ conflict.base }}</pre>
          <div v-for="variant in conflict.variants" :key="variant.head"><p>{{ variant.device_id }} {{ t("· reported actor") }} {{ variant.actor }}</p><pre>{{ variant.state }}</pre></div>
        </details>
        <label v-for="(_, field) in choices[conflict.id]" :key="field">{{ fieldLabel(String(field)) }}
          <select :value="JSON.stringify(choices[conflict.id]![field])" @change="selectValue(conflict, String(field), $event)">
            <option v-if="field in conflict.base" :value="JSON.stringify(conflict.base[field])">{{ valueLabel(String(field), conflict.base[field]) }} {{ t("· common ancestor") }}</option>
            <option v-for="variant in conflict.variants" :key="variant.head" :value="JSON.stringify(variant.state[field])">{{ valueLabel(String(field), variant.state[field]) }} · {{ variant.device_id.slice(0, 8) }}</option>
          </select>
          <input v-if="field === 'sequence_number'" v-model.number="choices[conflict.id]![field]" type="number" min="1" :aria-label="t('Reviewed follow-up sequence number')" @input="confirmed[conflict.id] = false" />
        </label>
        <label><input v-model="confirmed[conflict.id]" type="checkbox" /> {{ t("I reviewed the final values and their follow-up implications.") }}</label>
        <Button type="button" :disabled="busy || !confirmed[conflict.id]" @click="resolve(conflict)">{{ t("Save reviewed resolution") }}</Button>
      </article>
    </template>
    <p v-if="error" class="at-message error" role="alert">{{ errorText(String((error) ?? '')) }}</p>
    <details v-if="!isAndroidWorkspace()"><summary>{{ t('Advanced Google compatibility check') }}</summary><PhoneCompatibility :account-email="accountEmail" /></details>
  </section>
</template>

<style scoped>
.actions { margin-block:20px; }
.sync-progress { display:flex; align-items:center; gap:10px; }
.sync-spinner { width:18px; height:18px; flex:none; border:2px solid var(--at-border); border-top-color:var(--at-primary); border-radius:50%; animation:sync-spin .8s linear infinite; }
@keyframes sync-spin { to { transform:rotate(360deg); } }
@media (prefers-reduced-motion:reduce) { .sync-spinner { animation:none; border-color:var(--at-primary); } }
.sync-panel{margin-top:24px;padding-top:20px;border-top:1px solid var(--at-border)}p{line-height:1.5}label{display:block;margin:12px 0}input:not([type=checkbox]),textarea,select{display:block;width:100%;max-width:36em;padding:8px;background:var(--at-surface);color:var(--at-text);border:1px solid var(--at-border);border-radius:4px}textarea{overflow-wrap:anywhere}button{margin:4px 8px 4px 0}.conflict,.recovery{padding:16px;margin:16px 0;border:1px solid var(--at-border);border-radius:8px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}
</style>
