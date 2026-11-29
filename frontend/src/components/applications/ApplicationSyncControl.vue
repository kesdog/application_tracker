<script setup lang="ts">
import { t, messageText, errorText, intlLocale } from '../../i18n'

import { computed, onMounted, onUnmounted, ref, useId } from 'vue'
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import InputNumber from 'primevue/inputnumber'
import { getApplicationSync, startApplicationSync, type ApplicationSyncStatus } from '../../api'
import { mailReviewListHref, publicityReviewHref } from '../../workspaceApi'

const emit = defineEmits<{ changed: [] }>()
const result = ref<ApplicationSyncStatus | null>(null)
const starting = ref(false)
const error = ref('')
const initialDialog = ref(false)
const initialPublicity = ref(false)
const lookbackMonths = ref<number | null>(3)
const choiceAccount = ref<string | null>(null)
const id = useId()
const busy = computed(() => starting.value || result.value?.state === 'RUNNING')
const gmailUnavailable = computed(() => result.value?.gmail_ready === false)
const gmailProblem = computed(() => gmailUnavailable.value || ['SETUP_REQUIRED', 'FAILED'].includes(result.value?.gmail ?? ''))
let timer: ReturnType<typeof setTimeout> | undefined
let disposed = false
let version = 0
function accept(value: ApplicationSyncStatus, initiated = false) {
  const wasRunning = result.value?.state === 'RUNNING'
  result.value = value
  if (value.state === 'RUNNING') timer = setTimeout(() => void load(), 1000)
  else if ((wasRunning || initiated) && value.state !== 'IDLE') emit('changed')
}
async function load() {
  const current = ++version
  try {
    const value = await getApplicationSync()
    if (disposed || current !== version) return
    error.value = ''
    accept(value)
  } catch {
    if (disposed || current !== version) return
    error.value = t("Could not read sync progress. Your saved applications are kept.")
    if (result.value?.state === 'RUNNING') timer = setTimeout(() => void load(), 2000)
  }
}
async function sync(months?: number | null, includePublicity = false) {
  if (busy.value) return
  clearTimeout(timer)
  const current = ++version
  starting.value = true; error.value = ''
  try {
    // Refresh the selected account and saved scope before making a first-run choice.
    const status = await getApplicationSync()
    if (disposed || current !== version) return
    if (status.state === 'RUNNING') { accept(status); return }
    if (status.gmail_ready === false) {
      result.value = status; initialDialog.value = false
      return
    }
    if (includePublicity && result.value?.gmail_account !== status.gmail_account) {
      result.value = status
      error.value = t("The Google account changed. Choose the search again.")
      return
    }
    if (status.initial_scan_required && (months === undefined || choiceAccount.value !== (status.gmail_account ?? null))) {
      result.value = status; choiceAccount.value = status.gmail_account ?? null
      lookbackMonths.value = 3; initialPublicity.value = includePublicity; initialDialog.value = true; return
    }
    if (months !== undefined && (months === null || !Number.isInteger(months) || months < 1 || months > 120)) {
      error.value = t("Choose a whole number from 1 to 120 months."); return
    }
    const options = { ...(typeof months === 'number' ? { lookback_months: months } : {}),
      ...(includePublicity ? { include_publicity: true } : {}) }
    const value = await startApplicationSync(Object.keys(options).length ? options : undefined)
    initialDialog.value = false
    if (!disposed && current === version) accept(value, true)
  } catch (reason) {
    if (!disposed && current === version) error.value = reason instanceof Error ? reason.message : t("Unable to start sync. Try again.")
  } finally { if (!disposed && current === version) starting.value = false }
}
onMounted(() => void load())
onUnmounted(() => { disposed = true; version++; clearTimeout(timer) })
</script>
<template>
  <div class="application-sync" :aria-busy="busy">
    <Button v-if="!busy && gmailUnavailable" as="a" href="#/settings?tab=connections" severity="secondary" outlined :label="result?.gmail_account ? t('Reconnect Gmail') : t('Connect Gmail')" />
    <Button v-else type="button" class="mobile-icon-button" severity="secondary" outlined :aria-label="busy ? t('Syncing…') : result?.limit_reached ? t('Continue sync') : t('Sync applications')" :title="result?.limit_reached ? t('Continue sync') : t('Sync applications')" :disabled="busy" @click="sync(undefined, Boolean(result?.limit_reached && result.include_publicity))"><i :class="busy ? 'pi pi-spinner pi-spin' : 'pi pi-sync'" aria-hidden="true" /><span class="mobile-action-label">{{ busy ? t("Syncing…") : result?.limit_reached ? t("Continue sync") : t("Sync applications") }}</span></Button>
    <p v-if="!busy && gmailProblem" role="alert">{{ messageText(result?.gmail_message || t('Gmail was not checked. Connect Google in Settings and allow Read and search Gmail.')) }}</p>
    <p v-if="busy" role="status">{{ messageText(String((result?.phase === 'DRIVE' ? t("Synchronizing tracker records with Drive…") : t("Checking Gmail for new applications and updates… {p0}{p1} new emails checked.", { p0: result?.checked ?? 0, p1: result?.mail_limit ? t(' of {p0}', { p0: result.mail_limit }) : '' })) ?? '')) }}</p>
    <p v-else-if="result && result.state !== 'IDLE' && result.gmail !== 'SETUP_REQUIRED' && result.gmail !== 'NOT_RUN'" role="status">{{ result.created }} {{ t("new ·") }} {{ result.updated }} {{ t("updated applications ·") }} {{ result.checked }} {{ t("emails checked.") }} {{ result.drive === 'COMPLETED' ? t("Drive synchronized.") : t("Drive sync needs attention.") }}</p>
    <p v-if="result?.limit_reached" role="status">{{ t("Reached the") }} {{ result.mail_limit }}{{ t("-email limit. Saved changes are kept. Continue sync to check the remaining mail; previously checked emails do not count again.") }}</p>
    <p v-if="error" role="alert">{{ errorText(String((error) ?? '')) }}</p>
    <template v-if="!busy && result">
      <Button v-if="result.review_count" as="a" :href="mailReviewListHref" severity="secondary" outlined icon="pi pi-inbox" :label="t('Review emails ({p0})', { p0: result.review_count })" />
      <a v-if="result.publicity_count" :href="publicityReviewHref">{{ t("Review publicity ({p0})", { p0: result.publicity_count }) }}</a>
    </template>
    <details>
      <summary>{{ t('Sync details') }}</summary>
      <p v-if="result?.gmail_checked_through">{{ t("Gmail checked through") }} {{ new Date(result.gmail_checked_through).toLocaleString(intlLocale) }}. {{ result.limit_reached ? t("Remaining mail has not been marked as checked.") : t("Future syncs check newer mail.") }}</p>
      <p v-if="result?.gmail_scan_from">{{ t("Initial mail scan starts from") }} {{ new Date(result.gmail_scan_from).toLocaleDateString(intlLocale) }}.</p>
      <p><a href="#/settings?tab=connections">{{ t("Mail scan limit & connection settings") }}</a></p>
      <p v-for="warning in result?.warnings" :key="warning" class="warning">{{ messageText(warning) }}</p>
      <details v-if="result?.reviews?.length"><summary>{{ t("Recent emails needing review") }}</summary><ul><li v-for="review in result.reviews" :key="review.message_id"><a :href="review.url" target="_blank" rel="noopener noreferrer">{{ review.subject }}</a><p>{{ messageText(String((review.reason) ?? '')) }}</p></li></ul><p v-if="result.review_count > result.reviews.length">{{ t("Showing the 20 most recent emails needing review.") }}</p></details>
      <template v-if="!busy && result?.gmail_account && !gmailUnavailable">
        <p>{{ t("If a confirmation is still missing, check publicity senders after the regular search. Possible matches go to the publicity review list.") }}</p>
        <Button type="button" severity="secondary" text :label="t('Search publicity after regular mail')" @click="sync(undefined, true)" />
      </template>
    </details>
  </div>
  <Dialog v-model:visible="initialDialog" modal :header="t('Choose your first mail scan')" :draggable="false" :block-scroll="true" :style="{ width: '30rem', maxWidth: '95vw' }">
    <form class="first-scan-form" @submit.prevent="sync(lookbackMonths, initialPublicity)">
      <p v-if="choiceAccount">{{ t("For") }} {{ choiceAccount }}</p>
      <label :for="`${id}-months`">{{ t("How many months back should we check?") }}</label>
      <InputNumber v-model="lookbackMonths" :input-id="`${id}-months`" :min="1" :max="120" :max-fraction-digits="0" :use-grouping="false" :disabled="busy" :pt="{ pcInputText: { root: { 'aria-describedby': `${id}-months-help` } } }" />
      <p :id="`${id}-months-help`">{{ t("Default: 3 months. Choose 1–120. We will check application-related emails from that date onward. Your starting date stays fixed if more than one batch is needed.") }}</p>
      <p>{{ t("Later syncs check newer mail. Nothing is sent.") }}</p>
      <p v-if="error" role="alert">{{ errorText(String((error) ?? '')) }}</p>
      <div class="first-scan-actions"><Button type="button" severity="secondary" :disabled="busy" @click="initialDialog = false">{{ t("Cancel") }}</Button><Button type="submit" :disabled="busy">{{ t("Start mail scan") }}</Button></div>
    </form>
  </Dialog>
</template>
<style scoped>
.application-sync { display:flex; flex-direction:column; align-items:flex-end; gap:8px; max-width:620px; min-width:0; }
p { margin:0; font-size:13px; color:var(--at-text-muted); line-height:1.5; }a { font-size:13px; }details { width:100%; }summary { cursor:pointer; font-size:13px; font-weight:600; }ul { padding-left:20px; }li { margin:12px 0; overflow-wrap:anywhere; }
.warning, [role=alert] { color:var(--at-text); border-left:3px solid var(--at-due-soon); padding-left:10px; }
.first-scan-form { display:flex; flex-direction:column; gap:12px; min-width:0; }.first-scan-form p { overflow-wrap:anywhere; }.first-scan-form :deep(.p-inputnumber), .first-scan-form :deep(input) { width:100%; min-width:0; box-sizing:border-box; }
.first-scan-actions { display:flex; justify-content:flex-end; gap:10px; margin-top:8px; }label { display:block; font-weight:600; }
@media(max-width:650px) { .application-sync { align-items:flex-start; width:100%; } }
</style>
