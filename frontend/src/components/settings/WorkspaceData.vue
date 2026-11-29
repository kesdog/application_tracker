<script setup lang="ts">
import { t, messageText, errorText } from '../../i18n'

import { computed, ref, watch } from 'vue'
import Button from 'primevue/button'
import { listApplications, type Application } from '../../api'
import { applyImport, decideMailReview, downloadBackup, getMailReviews, getTrash, ignoreMailSender, mailReviewCreateHref, previewImport, previewMerge, mergeApplications,
  removeMailSenderFilter, restoreApplication, saveMailSenderFilter, validateRecovery,
  type ImportPreview, type MailFilterKind, type MailReview, type MailReviewPage, type MergePreview } from '../../workspaceApi'
import Pagination from '../../Pagination.vue'
import ScrollRegion from '../shared/ScrollRegion.vue'

const props = defineProps<{ openMailReview?: boolean; openPublicity?: boolean }>()
const busy = ref(false), error = ref(''), message = ref('')
const file = ref<File>(), preview = ref<ImportPreview>(), selected = ref<number[]>([]), duplicates = ref('skip'), dirty = ref(false)
const importPage = ref(1), trashPage = ref(1), reviewPage = ref(1)
const trash = ref<{ total: number; items: Application[] }>({ total: 0, items: [] })
const reviews = ref<MailReviewPage>({ total: 0, items: [], filters: [] })
const ignoredAddress = ref('')
const showPublicity = ref(Boolean(props.openPublicity))
const prioritySenders = computed(() => new Set(reviews.value.filters.filter(rule => rule.kind === 'priority').map(rule => rule.sender)))
const applications = ref<Application[]>([]), chosen = ref<Record<string, string>>({})
const reply = ref<Record<string, boolean>>({}), reminder = ref<Record<string, string>>({})
const mergeSource = ref(''), mergeTarget = ref(''), mergePlan = ref<MergePreview>(), mergeFields = ref<string[]>([]), mergeConfirmed = ref(false)
async function inspectMerge() { mergePlan.value = await previewMerge(mergeSource.value, mergeTarget.value); mergeFields.value = []; mergeConfirmed.value = false }
async function saveMerge() { if (!mergePlan.value || !mergeConfirmed.value) return; await mergeApplications(mergePlan.value, mergeFields.value); mergePlan.value = undefined; mergeSource.value = ''; mergeTarget.value = ''; applications.value = await listApplications(); message.value = t("Applications consolidated. Review archived follow-ups before resuming reminders."); window.dispatchEvent(new Event('tracker:invalidate')) }
const visibleRows = computed(() => preview.value?.rows.slice((importPage.value - 1) * 20, importPage.value * 20) ?? [])
async function perform(action: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true; error.value = ''; message.value = ''
  try { await action() } catch (reason) { error.value = reason instanceof Error ? reason.message : t("Unable to complete this action.") }
  finally { busy.value = false }
}
function chooseFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0]; preview.value = undefined; selected.value = []; dirty.value = false
}
async function inspect() {
  if (!file.value) return
  const result = await previewImport(file.value, preview.value?.mapping)
  preview.value = result; selected.value = result.rows.filter(row => !row.errors.length).map(row => row.row)
  importPage.value = 1; dirty.value = false
}
async function saveImport() {
  if (!file.value || !preview.value || dirty.value) return
  const result = await applyImport(file.value, preview.value.mapping, selected.value, duplicates.value)
  message.value = t("{p0} {p1} imported; {p2} {p3} skipped.", { p0: result.created.length, p1: result.created.length === 1 ? 'application' : 'applications', p2: result.skipped, p3: result.skipped === 1 ? 'duplicate' : 'duplicates' })
  preview.value = undefined; selected.value = []; window.dispatchEvent(new Event('tracker:invalidate'))
}
async function loadTrash() { trash.value = await getTrash(trashPage.value) }
async function loadReviews() {
  let [page, records] = await Promise.all([getMailReviews(reviewPage.value, showPublicity.value), listApplications()])
  const lastPage = Math.max(1, Math.ceil(page.total / 20))
  if (reviewPage.value > lastPage) {
    reviewPage.value = lastPage
    page = await getMailReviews(lastPage, showPublicity.value)
  }
  reviews.value = page; applications.value = records
  for (const item of page.items) {
    reminder.value[item.message_id] ??= 'keep'
    chosen.value[item.message_id] ??= item.application_id || ''
  }
}
async function changeReviewQueue(publicity: boolean) {
  if (showPublicity.value === publicity) return
  showPublicity.value = publicity; reviewPage.value = 1
  reviews.value = { ...reviews.value, items: [], total: 0 }
  await loadReviews()
}
watch(() => props.openPublicity, value => { void perform(() => changeReviewQueue(Boolean(value))) })
async function filterSender(item: MailReview, kind: MailFilterKind) {
  const { sender } = await saveMailSenderFilter(item.message_id, kind)
  await loadReviews()
  message.value = kind === 'priority'
    ? t("{p0} will be checked first on future syncs.", { p0: sender })
    : kind === 'publicity' ? t("{p0} moved to publicity.", { p0: sender }) : t("Emails from {p0} are now ignored.", { p0: sender })
  window.dispatchEvent(new Event('tracker:invalidate'))
}
async function addIgnoredAddress() {
  const { sender } = await ignoreMailSender(ignoredAddress.value.trim())
  ignoredAddress.value = ''
  await loadReviews()
  message.value = t("Emails from {p0} are now ignored.", { p0: sender })
  window.dispatchEvent(new Event('tracker:invalidate'))
}
async function removeFilter(sender: string) {
  await removeMailSenderFilter(sender)
  await loadReviews()
  message.value = t("Sender filter removed.")
  window.dispatchEvent(new Event('tracker:invalidate'))
}
async function decide(item: MailReview, action: 'ignore' | 'link') {
  const parent = applications.value.find(record => record.id === chosen.value[item.message_id])
  await decideMailReview(item.message_id, { action, application_id: parent?.id, expected_revision: parent?.revision,
    employer_reply: Boolean(reply.value[item.message_id]), followups: reminder.value[item.message_id] || 'keep' })
  await loadReviews(); window.dispatchEvent(new Event('tracker:invalidate')); message.value = t("Email review saved.")
}
function whenOpened(event: Event, action: () => Promise<unknown>) { if ((event.target as HTMLDetailsElement).open) void perform(action) }
</script>
<template>
  <section class="panel workspace-data" aria-labelledby="workspace-data-title" :aria-busy="busy">
    <h3 id="workspace-data-title">{{ t("Data & recovery") }}</h3>
    <p>{{ t("Bring existing records into your workspace, review imported emails, and keep a complete recovery copy.") }}</p>
    <p v-if="error" role="alert" class="at-message error">{{ errorText(String((error) ?? '')) }}</p><p v-if="message" role="status">{{ messageText(String((message) ?? '')) }}</p>
    <details><summary>{{ t("Import a spreadsheet") }}</summary>
      <p>{{ t("Choose CSV or XLSX (up to 10 MiB and 5,000 rows). Review columns and selected rows before saving. Dates use YYYY-MM-DD. Formula cells must be replaced with values.") }}</p>
      <label>{{ t("Spreadsheet") }}<input type="file" accept=".csv,.xlsx" :disabled="busy" @change="chooseFile" /></label>
      <Button type="button" :disabled="busy || !file" @click="perform(inspect)">{{ t("Preview import") }}</Button>
      <template v-if="preview">
        <div class="mapping"><label v-for="header in preview.headers" :key="header">{{ header }}<select v-model="preview.mapping[header]" :disabled="busy" @change="dirty = true"><option value="">{{ t("Ignore column") }}</option><option v-for="field in preview.fields" :key="field" :value="field">{{ field.replaceAll('_', ' ') }}</option></select></label></div>
        <p v-if="dirty">{{ t("Column mapping changed. Preview again before importing.") }}</p>
        <ScrollRegion :label="t('Import a spreadsheet')"><table class="at-striped-table"><thead><tr><th>{{ t("Import") }}</th><th>{{ t("Row") }}</th><th>{{ t("Company / role") }}</th><th>{{ t("Review") }}</th></tr></thead><tbody><tr v-for="row in visibleRows" :key="row.row"><td><input v-model="selected" type="checkbox" :value="row.row" :disabled="busy || Boolean(row.errors.length)" :aria-label="t('Import row {p0}', { p0: row.row })" /></td><td>{{ row.row }}</td><td>{{ row.application.company }} · {{ row.application.job_title }}</td><td>{{ row.errors.join('; ') || (row.duplicates.length ? t("Possible duplicate") : t("Ready")) }}</td></tr></tbody></table></ScrollRegion>
        <Pagination v-model:page="importPage" :total="preview.rows.length" :page-size="20" :label="t('import rows')" />
        <label>{{ t("Possible duplicates") }}<select v-model="duplicates" :disabled="busy"><option value="skip">{{ t("Skip matching existing applications") }}</option><option value="create">{{ t("Create another application after review") }}</option></select></label>
        <Button type="button" :disabled="busy || dirty || !selected.length" @click="perform(saveImport)">{{ t("Import") }} {{ selected.length }} {{ t("selected rows") }}</Button>
      </template>
    </details>
    <details :open="openMailReview || undefined" @toggle="whenOpened($event, loadReviews)"><summary>{{ t("Review imported emails") }}</summary>
      <p>{{ t("Read the original email, choose its application, and decide what should happen to existing reminders. Linking never changes the application outcome.") }}</p>
      <div class="actions">
        <Button type="button" severity="secondary" :outlined="showPublicity" :aria-pressed="!showPublicity" :disabled="busy" @click="perform(() => changeReviewQueue(false))">{{ t("Application emails") }}</Button>
        <Button type="button" severity="secondary" :outlined="!showPublicity" :aria-pressed="showPublicity" :disabled="busy" @click="perform(() => changeReviewQueue(true))">{{ t("Publicity") }}</Button>
      </div>
      <p v-if="showPublicity">{{ t("Publicity is checked only when you choose a last-resort search from the Applications page.") }}</p>
      <details>
        <summary>{{ t("Manage sender filters") }}</summary>
        <p>{{ t("Add a relevant email to filters to check its exact sender first. Mark a sender as publicity to move its emails out of the main review list.") }}</p>
        <form @submit.prevent="perform(addIgnoredAddress)">
          <label>{{ t("Sender email address") }}<input v-model="ignoredAddress" type="email" required maxlength="254" :disabled="busy" /></label>
          <Button type="submit" :disabled="busy || !ignoredAddress.trim()">{{ t("Ignore sender") }}</Button>
        </form>
        <p>{{ t("Ignored senders are skipped during scans and hidden from email review.") }}</p>
        <ul><li v-for="rule in reviews.filters" :key="rule.sender">
          {{ rule.sender }} · {{ rule.kind === 'priority' ? t("Priority sender") : rule.kind === 'publicity' ? t("Publicity") : t("Ignored sender") }}
          <Button v-if="!rule.built_in" type="button" severity="secondary" text :disabled="busy" :aria-label="t('Remove filter for {p0}', { p0: rule.sender })" @click="perform(() => removeFilter(rule.sender))">{{ t("Remove filter") }}</Button>
        </li></ul>
      </details>
      <p v-if="!busy && !reviews.total">{{ showPublicity ? t("No publicity emails awaiting review.") : t("No emails awaiting review for the connected account.") }}</p>
      <article v-for="item in reviews.items" :key="item.message_id" class="review-item">
        <a :href="item.url" target="_blank" rel="noopener noreferrer">{{ item.subject }}</a><p>{{ messageText(String((item.reason) ?? '')) }}</p>
        <p v-if="item.sender">{{ item.sender }}<template v-if="prioritySenders.has(item.sender)"> · {{ t("Priority sender") }}</template></p>
        <div class="actions">
          <Button as="a" :href="mailReviewCreateHref(item.message_id)">{{ t("Create an application from this email") }}</Button>
          <Button v-if="!item.sender || !prioritySenders.has(item.sender)" type="button" severity="secondary" :disabled="busy" @click="perform(() => filterSender(item, 'priority'))">{{ t("Add to filters") }}</Button>
          <Button v-if="!showPublicity" type="button" severity="secondary" text :disabled="busy" @click="perform(() => filterSender(item, 'publicity'))">{{ t("Mark sender as publicity") }}</Button>
          <Button type="button" severity="secondary" text :disabled="busy" @click="perform(() => filterSender(item, 'ignore'))">{{ t("Ignore sender") }}</Button>
          <Button type="button" severity="secondary" text :disabled="busy" @click="perform(() => decide(item, 'ignore'))">{{ t("Dismiss email") }}</Button>
        </div>
        <details><summary>{{ t("Link to an existing application") }}</summary>
        <label>{{ t("Application") }}<select v-model="chosen[item.message_id]" :disabled="busy"><option value="">{{ t("Choose application") }}</option><option v-for="record in applications" :key="record.id" :value="record.id">{{ record.company }} · {{ record.job_title }} · {{ record.date_applied }}</option></select></label>
        <a v-if="chosen[item.message_id]" :href="`#/applications/${chosen[item.message_id]}`" target="_blank" rel="noopener noreferrer">{{ t("Review selected application") }}</a>
        <label><input v-model="reply[item.message_id]" type="checkbox" :disabled="busy" /> {{ t("This is an employer reply") }}</label>
        <label>{{ t("Existing follow-ups") }}<select v-model="reminder[item.message_id]" :disabled="busy"><option value="keep">{{ t("Keep current reminders") }}</option><option value="pause">{{ t("Pause job reminders") }}</option><option value="archive">{{ t("Archive unsent follow-ups") }}</option></select></label>
        <Button type="button" :disabled="busy || !chosen[item.message_id]" @click="perform(() => decide(item, 'link'))">{{ t("Link after review") }}</Button>
        </details>
      </article>
      <Pagination v-model:page="reviewPage" :total="reviews.total" :page-size="20" :label="t('emails needing review')" @update:page="perform(loadReviews)" />
    </details>
    <details @toggle="whenOpened($event, async () => { applications = await listApplications() })"><summary>{{ t("Consolidate duplicate applications") }}</summary>
      <p>{{ t("Keep one application and choose which details to take from the duplicate. Original work and audit history remain in Trash; copies of notes, tasks, interviews, documents and follow-ups appear on the kept application. Copied unsent follow-ups are archived and reminders are paused for review.") }}</p>
      <label>{{ t("Keep application") }}<select v-model="mergeTarget" :disabled="busy" @change="mergePlan = undefined"><option value="">{{ t("Choose application") }}</option><option v-for="item in applications" :key="item.id" :value="item.id">{{ item.company }} · {{ item.job_title }} · {{ item.date_applied }}</option></select></label>
      <label>{{ t("Duplicate application") }}<select v-model="mergeSource" :disabled="busy" @change="mergePlan = undefined"><option value="">{{ t("Choose duplicate") }}</option><option v-for="item in applications.filter(item => item.id !== mergeTarget)" :key="item.id" :value="item.id">{{ item.company }} · {{ item.job_title }} · {{ item.date_applied }}</option></select></label>
      <Button type="button" :disabled="busy || !mergeTarget || !mergeSource || mergeTarget === mergeSource" @click="perform(inspectMerge)">{{ t("Review consolidation") }}</Button>
      <template v-if="mergePlan"><ScrollRegion :label="t('Consolidate duplicate applications')"><table class="at-striped-table"><thead><tr><th>{{ t("Take duplicate value") }}</th><th>{{ t("Field") }}</th><th>{{ t("Kept value") }}</th><th>{{ t("Duplicate value") }}</th></tr></thead><tbody><tr v-for="field in mergePlan.fields" :key="field"><td><input v-model="mergeFields" :value="field" type="checkbox" :aria-label="t('Use duplicate {p0}', { p0: field })" :disabled="busy" @change="mergeConfirmed = false" /></td><td>{{ field.replaceAll('_', ' ') }}</td><td>{{ mergePlan.target[field as keyof Application] ?? t("Empty") }}</td><td>{{ mergePlan.source[field as keyof Application] ?? t("Empty") }}</td></tr></tbody></table></ScrollRegion><p>{{ t("Work copied:") }} {{ Object.entries(mergePlan.counts).map(([kind, count]) => `${count} ${kind.replaceAll('_', ' ')}`).join(' · ') }}.</p><p>{{ t("Restoring the original from Trash will also restore its original work, which may then duplicate the copies.") }}</p><label><input v-model="mergeConfirmed" type="checkbox" :disabled="busy" /> {{ t("I reviewed both applications and the field choices.") }}</label><Button type="button" :disabled="busy || !mergeConfirmed" @click="perform(saveMerge)">{{ t("Consolidate reviewed applications") }}</Button></template>
    </details>
    <details @toggle="whenOpened($event, loadTrash)"><summary>{{ t("Deleted applications") }}</summary><p>{{ t("Restore applications with their history and documents. Reminders stay paused until you review and resume them.") }}</p>
      <p v-if="!trash.total">{{ t("No deleted applications.") }}</p><ul><li v-for="item in trash.items" :key="item.id">{{ item.company }} · {{ item.job_title }} <Button type="button" severity="secondary" :disabled="busy" @click="perform(async () => { await restoreApplication(item); await loadTrash(); message = t('Application restored with reminders paused.'); })">{{ t("Restore") }}</Button></li></ul>
      <Pagination v-model:page="trashPage" :total="trash.total" :page-size="20" :label="t('deleted applications')" @update:page="perform(loadTrash)" />
    </details>
    <details><summary>{{ t("Back up and verify recovery") }}</summary><p>{{ t("A full backup includes your records and uploaded documents. Keep it private and store a copy away from this device. Google credentials and recovery keys need their separate recovery process.") }}</p>
      <Button type="button" :disabled="busy" @click="perform(async () => { await downloadBackup(); message = t('Backup downloaded. Keep an off-device copy.') })">{{ t("Download full backup") }}</Button>
      <label>{{ t("Verify a backup ZIP") }}<input type="file" accept=".zip" :disabled="busy" @change="(event) => { const selectedFile = (event.target as HTMLInputElement).files?.[0]; if (selectedFile) perform(async () => { const result = await validateRecovery(selectedFile); message = t('{p0} {p1} applications.', { p0: result.message, p1: result.applications }) }) }" /></label>
      <p>{{ t("Verification restores an isolated temporary copy. To recover your installation, stop the tracker, extract the ZIP, and use the documented recovery command with a new empty data directory. Your open workspace is never overwritten.") }}</p>
    </details>
  </section>
</template>
<style scoped>
.workspace-data { background:var(--at-surface); border:1px solid var(--at-border); border-radius:8px; padding:24px; margin:20px 0; overflow-wrap:anywhere; }
p { color:var(--at-text-muted); line-height:1.6; } details { border-top:1px solid var(--at-border); padding:16px 0; } summary { cursor:pointer; font-weight:650; } label { display:flex; flex-direction:column; gap:6px; margin:12px 0; } label:has(input[type=checkbox]) { flex-direction:row; align-items:center; } select, input:not([type=checkbox]) { width:100%; padding:10px; border:1px solid var(--at-border); border-radius:6px; background:var(--at-surface); color:var(--at-text); font:inherit; } .mapping { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:12px; } .actions { display:flex; flex-wrap:wrap; gap:10px; }.workspace-data :deep(.scroll-region) { margin-block:20px; } table { width:100%; min-width:40rem; text-align:left; }th,td { padding:10px; border-bottom:1px solid var(--at-border); }.review-item { margin:16px 0; padding:12px; border:1px solid var(--at-border); border-radius:8px; }li { display:flex; align-items:center; flex-wrap:wrap; gap:12px; margin:16px 0; }@media(max-width:480px) { .workspace-data { padding:14px; } }
</style>
