<script setup lang="ts">
import { t, messageText, errorText } from '../../i18n'

import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import Button from 'primevue/button'
import BusyIndicator from '../shared/BusyIndicator.vue'
import RecipientPageReports from './RecipientPageReports.vue'
import { chooseRecipient, fetchRecipients, pauseRecipientSearch, prioritizeRecipientSearch, getRecipientState, updateApplication, updateFollowUp, type FollowUp, type RecipientCandidate, type RecipientState } from '../../api'
const props = defineProps<{ applicationId: string; followup?: FollowUp; disabled?: boolean; closed?: boolean; embedded?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const state = ref<RecipientState | null>(null)
const selected = ref('')
const email = ref('')
const name = ref('')
const error = ref('')
const notice = ref('')
const busy = ref(false)
const loading = ref(true)
const pageLimit = ref<number | ''>(6)
const limitDirty = ref(false)
const limitRevision = ref<number>()
const limitValid = computed(() => typeof pageLimit.value === 'number' && Number.isInteger(pageLimit.value) && pageLimit.value >= 1 && pageLimit.value <= 100)
let version = 0
let timer: ReturnType<typeof setInterval> | undefined
let disposed = false
const active = computed(() => ['QUEUED', 'RUNNING'].includes(state.value?.job?.state ?? ''))
const investigating = computed(() => ['WAITING_AGENT', 'RUNNING', 'RETRY'].includes(state.value?.investigation?.state ?? ''))
const investigationMessage = computed(() => ({
  WAITING_AGENT: 'Crawler evidence saved. Waiting for an agent to investigate the missing recipient.',
  RUNNING: 'An agent is inspecting the collected evidence and following the employer trail.',
  PAUSED: 'Recipient investigation is paused. Run next to resume with the saved evidence.',
  RETRY: 'Investigation will retry automatically after a temporary provider failure.',
  AUTH_REQUIRED: 'Investigation needs a provider connection. See recipient queue connection status.',
  BLOCKED_PROVIDER: 'Investigation stopped after bounded retries. Provider access is still unavailable.',
  VERIFIED: 'An agent found a source-backed recipient. Review the finding below.',
  NO_EMAIL: 'Investigation completed without a usable recruiting email.',
  PORTAL_ONLY: 'Investigation found an application portal; no usable recruiting email was verified.',
  UNRESOLVED: 'An agent reviewed the available evidence but could not establish a reliable hiring contact.',
  CANCELLED: 'Investigation stopped because the application or recipient context changed.',
} as Record<string, string>)[state.value?.investigation?.state ?? ''] ?? '')
const item = computed(() => state.value?.followups.find(f => f.id === (props.followup?.id ?? selected.value)))
const dirty = computed(() => email.value !== (item.value?.recipient_email ?? '') || name.value !== (item.value?.recipient_name ?? ''))
const blocked = computed(() => busy.value || props.disabled || props.closed)
const labels = { recruiter_hr: 'Recruiter / HR', technical_lead: 'Technical lead', general_contact: 'General company contact' }
const categories: Record<string, string> = { vacancy_specific_contact: 'Published vacancy contact', named_recruiter: 'Named recruiter', recruitment_mailbox: 'Recruitment mailbox', general_company_mailbox: 'General mailbox · verify recruitment purpose', named_other_contact: 'Named contact · hiring role unconfirmed' }
function category(candidate: RecipientCandidate) { return t(categories[candidate.contact_priority?.category ?? ''] || labels[candidate.kind]) }
function needsReview(candidate: RecipientCandidate) { return candidate.requires_review || candidate.company_match !== 'confirmed' || candidate.contact_priority?.outreach_eligible !== true || candidate.stale || candidate.fit?.region?.state === 'mismatch' || candidate.fit?.sector?.state === 'mismatch' }
function sourceContext(candidate: RecipientCandidate) { return [candidate.fit?.region?.observed || candidate.source_region, candidate.fit?.sector?.observed || candidate.source_sector].filter(Boolean).join(' · ') }
function resetForm() { email.value = item.value?.recipient_email ?? ''; name.value = item.value?.recipient_name ?? '' }
async function load() {
  const current = ++version
  const keepEdits = dirty.value
  try {
    const result = await getRecipientState(props.applicationId)
    if (current !== version || disposed) return
    state.value = result
    if (!limitDirty.value) { pageLimit.value = result.page_limit ?? result.page_limit_override ?? result.default_page_limit ?? 6; limitRevision.value = result.application_revision }
    if (!result.followups.some(f => f.id === selected.value)) selected.value = result.followups.find(f => !f.recipient_email)?.id ?? result.followups[0]?.id ?? ''
    if (!keepEdits) resetForm()
  } catch (reason) { if (current === version) error.value = reason instanceof Error ? reason.message : t("Unable to load recipients.") }
  finally { if (current === version) loading.value = false }
}
async function perform(action: () => Promise<unknown>, message: string, changed = false) {
  busy.value = true; error.value = ''; notice.value = ''
  try { await action(); notice.value = message; await load(); if (changed) { resetForm(); emit('changed') } }
  catch (reason) { error.value = reason instanceof Error ? reason.message : t("Unable to save. Your entries are retained.") }
  finally { busy.value = false }
}
function queue() { return perform(() => fetchRecipients(props.applicationId), t("Recipient search queued. You can continue working.")) }
function pauseSearch() { return perform(() => pauseRecipientSearch(props.applicationId), t('Recipient search paused. Saved reports are kept.')) }
function prioritizeSearch() { return perform(() => prioritizeRecipientSearch(props.applicationId), t('Recipient search prioritized. It will run next when the queue is active.')) }
function refresh() { return perform(() => fetchRecipients(props.applicationId, true), t("Source refresh queued. Saved pages may be fetched again within the page limit.")) }
function saveLimit() { if (!limitValid.value) return; return perform(async () => { await updateApplication(props.applicationId, { recipient_page_limit: Number(pageLimit.value), expected_revision: limitRevision.value }); limitDirty.value = false }, t("Page limit saved. It applies when the next research run starts.")) }
function useCandidate(candidate: RecipientCandidate) {
  if (!item.value) return
  return perform(() => chooseRecipient(props.applicationId, item.value!.id, candidate.id, item.value!.revision), t("Recipient selected. Review the message before sending."), true)
}
function saveManual() {
  if (!item.value) return
  return perform(async () => { await updateFollowUp(props.applicationId, item.value!.id, { recipient_email: email.value.trim() || null, recipient_name: name.value.trim() || null, expected_revision: item.value!.revision }); }, t("Recipient saved. Nothing was sent."), true)
}
function sourceLink(value: string) { try { const url = new URL(value); return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? value : '' } catch { return '' } }
watch(() => [props.applicationId, props.followup?.revision], (value, old) => { if (value[0] !== old?.[0]) { limitDirty.value = false; state.value = null; email.value = ''; name.value = ''; selected.value = '' }; void load() }, { immediate: true })
watch(selected, resetForm)
function invalidate(event: Event) { if ((event as CustomEvent).detail?.application_id === props.applicationId) void load() }
onMounted(() => { timer = setInterval(() => { if (active.value || investigating.value) void load() }, 2000); window.addEventListener('tracker:invalidate', invalidate) })
onUnmounted(() => { disposed = true; version++; clearInterval(timer); window.removeEventListener('tracker:invalidate', invalidate) })
</script>

<template>
  <section class="recipients" :class="{ embedded }" :aria-label="t('Follow-up recipients')">
    <div class="heading"><h3 v-if="!embedded">{{ t("Follow-up recipients") }}</h3><div class="actions"><Button type="button" severity="secondary" :disabled="blocked || active || limitDirty" @click="queue">{{ state?.job ? t("Fetch recipients again") : t("Fetch recipients") }}</Button><Button v-if="active || investigating" type="button" severity="secondary" :disabled="blocked" @click="pauseSearch">{{ t('Pause search') }}</Button><Button v-if="state?.job?.state === 'QUEUED' || state?.job?.state === 'PAUSED' || investigating" type="button" :disabled="blocked" @click="prioritizeSearch">{{ t('Run next') }}</Button></div></div>
    <p v-if="state?.queue_paused" role="status">{{ t('Recipient searches are paused. Resume them in Follow-ups → Recipients.') }}</p>
    <details class="research-options"><summary>{{ t("Search settings") }}</summary><div class="limit-controls"><label>{{ t("New pages per research run") }}<input v-model.number="pageLimit" type="number" min="1" max="100" :disabled="blocked || loading" @input="limitDirty = true" /></label><Button type="button" severity="secondary" :disabled="blocked || loading || !limitDirty || !limitValid" @click="saveLimit">{{ t("Save page limit") }}</Button><p class="hint">{{ t("Saved limit:") }} {{ state?.page_limit ?? 6 }} {{ t("pages. Running searches keep their starting limit.") }}</p><Button type="button" severity="secondary" :disabled="blocked || active || limitDirty" @click="refresh">{{ t("Refresh saved pages") }}</Button></div></details>
    <BusyIndicator v-if="loading" :label="t('Loading recipients…')" />
    <BusyIndicator v-else-if="active" :label="state?.job?.state === 'QUEUED' ? t('Recipient search queued · up to five jobs run at once') : t('Finding recipients…')" />
    <p v-if="error" class="at-message error" role="alert">{{ errorText(String((error) ?? '')) }}</p><p v-if="notice" class="at-message success" role="status">{{ messageText(String((notice) ?? '')) }}</p>
    <p v-if="state?.missing_followups" class="at-message warning">{{ state.missing_followups }} {{ t("email follow-up") }}{{ state.missing_followups === 1 ? '' : 's' }} {{ t("still need a recipient.") }}</p>
    <p v-if="state?.job?.state === 'NO_RESULTS'">{{ t("No suitable public recipient was found. Enter a known address or try again.") }}</p>
    <p v-if="state?.job?.error" class="at-message warning">{{ errorText(String((state.job.error) ?? '')) }}</p>
    <p v-if="investigationMessage" role="status" class="at-message" :class="state?.investigation?.state === 'VERIFIED' ? 'success' : 'warning'">{{ t(investigationMessage) }}<span v-if="state?.investigation?.result?.summary"> {{ state.investigation.result.summary }}</span> <a v-if="state?.investigation?.result?.portal_url && sourceLink(state.investigation.result.portal_url)" :href="sourceLink(state.investigation.result.portal_url)" target="_blank" rel="noopener noreferrer">{{ t("Open application portal") }}</a></p>
    <p v-if="state?.job?.page_counts?.fetched_pages !== undefined && !active" class="hint">{{ t("Last run:") }} {{ state.job.page_counts.fetched_pages ?? 0 }} {{ t("pages fetched ·") }} {{ state.job.page_counts.reused_pages ?? 0 }} {{ t("saved reports reused.") }}</p>
    <div v-if="state?.job?.page_counts?.posting_search?.matches.length"><p>{{ t('Possible job postings — verify these are the original vacancy:') }}</p><ul><li v-for="posting in state.job.page_counts.posting_search.matches" :key="posting.posting_url"><a v-if="sourceLink(posting.posting_url)" :href="sourceLink(posting.posting_url)" target="_blank" rel="noopener noreferrer">{{ posting.title || posting.posting_url }}</a> · {{ posting.company }}</li></ul></div>
    <p v-else-if="state?.job?.page_counts?.posting_search && !active" class="hint">{{ t('No matching job posting was confirmed; the search may be incomplete.') }}</p>
    <details v-if="state?.job?.warnings.length"><summary>{{ t("Search limitations") }}</summary><ul><li v-for="warning in state.job.warnings" :key="warning">{{ warning }}</li></ul></details>
    <label v-if="!followup && (state?.followups.length ?? 0) > 1">{{ t("Choose follow-up") }}<select v-model="selected" :disabled="blocked"><option v-for="f in state?.followups ?? []" :key="f.id" :value="f.id">#{{ f.sequence_number }} · {{ f.recipient_email || t("Recipient needed") }}</option></select></label>
    <p v-if="item?.recipient_email">{{ t("Selected recipient:") }} <strong>{{ item.recipient_name || item.recipient_email }}</strong><span v-if="item.recipient_name"> · {{ item.recipient_email }}</span></p>
    <div class="candidates"><article v-for="candidate in state?.candidates ?? []" :key="candidate.id"><strong>{{ candidate.name || candidate.email }}</strong><p>{{ category(candidate) }}<span v-if="candidate.role"> · {{ candidate.role }}</span></p><p v-if="candidate.name || !candidate.email">{{ candidate.email || t("No public email found. Enter a confirmed address manually.") }}</p><details class="candidate-evidence"><summary>{{ t("Contact evidence") }}</summary><p class="hint">{{ candidate.evidence }}</p><p><a v-if="sourceLink(candidate.source_url)" :href="sourceLink(candidate.source_url)" target="_blank" rel="noopener noreferrer">{{ t("View source") }}</a> · {{ candidate.vacancy_match === 'published_for_vacancy' ? t("Source names this contact for the vacancy") : t("Vacancy responsibility unconfirmed") }}<span v-if="candidate.company_match !== 'confirmed'"> {{ t("· Employer identity needs verification") }}</span><span v-if="candidate.stale"> {{ t("· Older cached evidence") }}</span><span v-if="!candidate.context_current"> {{ t("· Job changed since this search") }}</span></p><p v-if="sourceContext(candidate)" class="hint">{{ t("Source context:") }} {{ sourceContext(candidate) }}{{ t(". Confirm its relevance to this job.") }}</p><p v-if="needsReview(candidate)" class="at-message warning">{{ t("Verify the hiring employer, recruitment purpose and team, then enter a confirmed address manually.") }}</p><p v-if="candidate.email" class="hint">{{ candidate.email_status === 'application_message' ? t("Address from the application message; deliverability has not been checked.") : t("Email published on the source; deliverability has not been checked.") }}</p><p v-for="profile in candidate.profile_urls ?? []" :key="profile.url"><a v-if="sourceLink(profile.url)" :href="sourceLink(profile.url)" target="_blank" rel="noopener noreferrer">{{ messageText(String((profile.label || t("Public profile")) ?? '')) }}</a></p></details><Button type="button" :disabled="blocked || dirty || !item || !candidate.email || candidate.excluded || needsReview(candidate) || !candidate.context_current" @click="useCandidate(candidate)">{{ t("Use this recipient") }}</Button></article></div>
    <form v-if="item" @submit.prevent="saveManual"><fieldset :disabled="blocked"><legend>{{ t("Enter a recipient manually") }}</legend><div class="grid"><label>{{ t("Recipient email") }}<input v-model="email" type="email" maxlength="320" :placeholder="t('recruiter@company.com')" /></label><label>{{ t("Recipient name (optional)") }}<input v-model="name" maxlength="300" /></label></div><Button type="submit" :disabled="blocked || !dirty">{{ t("Save recipient") }}</Button></fieldset></form>
    <p v-else-if="!loading">{{ t("Create or reopen an email follow-up to assign a recipient.") }}</p>
    <RecipientPageReports :application-id="applicationId" :revision="state?.job?.state + ':' + state?.job?.attempts" />
  </section>
</template>

<style scoped>
.recipients.embedded { margin:14px 0 0; padding:0; border:0; border-radius:0; background:transparent; }
.research-options { margin:14px 0; }.research-options > summary { cursor:pointer; font-weight:600; }.limit-controls{display:grid;justify-items:start;gap:16px;padding:20px 0;border-bottom:1px solid var(--at-border)}.limit-controls > *{margin:0}.research-options + .busy-indicator{margin-top:16px}.limit-controls input[type=number]{max-width:180px}
.recipients{padding:18px;border:1px solid var(--at-border);border-radius:8px;background:var(--at-surface);margin:18px 0}.heading{display:flex;justify-content:space-between;gap:12px;align-items:center;flex-wrap:wrap}.heading h3{margin:0}.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}label{display:block;font-weight:600;margin:10px 0}input,select{display:block;width:100%;box-sizing:border-box;margin-top:6px;padding:9px;font:inherit;background:var(--at-surface);color:var(--at-text);border:1px solid var(--at-border);border-radius:5px}fieldset{border:0;padding:0;margin:16px 0}legend{font-weight:600}.candidates article{border-top:1px solid var(--at-border);padding:20px 0}.candidate-evidence{margin-block:16px}.recipients > form{margin-top:24px}p{overflow-wrap:anywhere}.hint{font-size:13px;color:var(--at-text-muted)}@media(max-width:650px){.grid{grid-template-columns:1fr}}
</style>
