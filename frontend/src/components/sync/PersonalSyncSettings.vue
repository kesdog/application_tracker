<script setup lang="ts">
import { onMounted, ref } from 'vue'
import Button from 'primevue/button'
import { t, errorText, intlLocale } from '../../i18n'
import { syncClient, type PersonalConflict, type PersonalSyncStatus } from '../../syncClient'

defineProps<{ driveReady: boolean }>()
const emit = defineEmits<{ synced: [] }>()
const status = ref<PersonalSyncStatus | null>(null), enabled = ref(false), busy = ref(false), error = ref('')
const conflicts = ref<PersonalConflict[]>([]), choices = ref<Record<string, string>>({})
async function refresh() {
  try {
    status.value = await syncClient.personalStatus()
    enabled.value = status.value.enabled
    const updated = status.value.conflicts ? await syncClient.personalConflicts() : []
    for (const conflict of updated) {
      const previous = conflicts.value.find(item => item.key === conflict.key)
      if (!previous || JSON.stringify(previous.heads) !== JSON.stringify(conflict.heads)) delete choices.value[conflict.key]
    }
    conflicts.value = updated
  } catch (reason) { error.value = reason instanceof Error ? reason.message : t('Could not load CV and contact sync.') }
}
async function perform(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true; error.value = ''
  try { await action() }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t('CV and contact sync could not finish.') }
  finally { await refresh(); busy.value = false }
}
function save() { return perform(async () => {
  status.value = await syncClient.configurePersonal(enabled.value)
  if (enabled.value) {
    const result = await syncClient.run()
    if (result.error) throw new Error(result.error)
    emit('synced')
  }
}) }
function resolve(conflict: PersonalConflict) { return perform(async () => {
  if (!choices.value[conflict.key]) return
  await syncClient.resolvePersonal(conflict, choices.value[conflict.key]!)
  const result = await syncClient.run()
  if (result.error) throw new Error(result.error)
  emit('synced')
}) }
onMounted(refresh)
defineExpose({ refresh })
</script>

<template>
  <section class="personal-sync" aria-labelledby="personal-sync-title" :aria-busy="busy">
    <h4 id="personal-sync-title">{{ t('Encrypted CVs and contacts') }}</h4>
    <p>{{ t('Sync the General CV, application CVs, saved contacts and discovered recipient suggestions. Filenames and contents are encrypted before upload to Google Drive. Enable this on each device.') }}</p>
    <p>{{ t('Notes, messages and sign-in credentials stay on their device. Imported recipient suggestions still need review.') }}</p>
    <p>{{ t('Encryption uses your paired workspace key. Google account recovery can restore that key.') }}</p>
    <form @submit.prevent="save">
      <label><input v-model="enabled" type="checkbox" :disabled="busy || !driveReady || !status" /> {{ t('Sync CVs and contacts on this device') }}</label>
      <Button type="submit" :disabled="busy || !driveReady || !status">{{ enabled ? t('Save and sync') : t('Save settings') }}</Button>
    </form>
    <p v-if="busy" role="status">{{ t('Synchronizing CVs and contacts…') }}</p>
    <template v-if="status">
      <p v-if="status.last_success">{{ t('Last CV/contact sync: {p0}', { p0: new Date(status.last_success).toLocaleString(intlLocale) }) }}</p>
      <p>{{ t('{p0} personal changes waiting to upload · {p1} conflicts', { p0: status.pending_uploads, p1: status.conflicts }) }}</p>
      <p v-if="status.waiting_for_applications">{{ t('Some personal records are waiting for their applications to download.') }}</p>
      <p v-if="!status.enabled">{{ t('Transfer is paused on this device. Existing encrypted cloud files are kept.') }}</p>
      <p v-if="status.error" role="alert">{{ errorText(status.error) }}</p>
    </template>
    <article v-for="conflict in conflicts" :key="conflict.key" class="personal-conflict">
      <p>{{ t('Different CV or contact versions need review. Your local version has been kept.') }}</p>
      <label>{{ t('Version to keep') }}
        <select v-model="choices[conflict.key]" :disabled="busy">
          <option value="">{{ t('Choose a version') }}</option>
          <option value="local">{{ t('Keep the current version on this device') }}</option>
          <option v-for="version in conflict.versions" :key="version.head" :value="version.head">{{ version.filename || version.contact_name || t('Contact') }} · {{ version.head.slice(0, 8) }}{{ version.deleted ? ' · ' + t('Removed') : '' }}</option>
        </select>
      </label>
      <pre v-if="conflict.versions.find(version => version.head === choices[conflict.key])?.preview">{{ conflict.versions.find(version => version.head === choices[conflict.key])?.preview }}</pre>
      <Button type="button" :disabled="busy || !choices[conflict.key]" @click="resolve(conflict)">{{ t('Save reviewed version') }}</Button>
    </article>
    <p v-if="error" role="alert">{{ errorText(error) }}</p>
    <Button type="button" severity="secondary" :disabled="busy" @click="refresh">{{ t('Refresh CV/contact status') }}</Button>
  </section>
</template>

<style scoped>
.personal-sync{margin-top:24px;padding-top:20px;border-top:1px solid var(--at-border)}h4{font-size:1.05rem;margin:0 0 12px}p{line-height:1.5}form{display:flex;flex-wrap:wrap;align-items:center;gap:12px}label{display:flex;align-items:center;gap:10px;min-height:44px}input{width:20px;height:20px}.personal-conflict{margin:16px 0;padding:16px;border:1px solid var(--at-border);border-radius:8px}select{max-width:100%;min-height:44px;padding:8px;color:var(--at-text);background:var(--at-surface);border:1px solid var(--at-border);border-radius:6px}pre{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.5}button{min-height:44px}
</style>
