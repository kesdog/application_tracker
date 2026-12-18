<script setup lang="ts">
import { errorText, fieldLabel, intlLocale, languages, languageSaveError, locale, messageText, setLocale, t } from '../i18n'
import { usePhoneWorkspace, type PhoneWorkspaceOptions } from './usePhoneWorkspace'
import UpdateNotice from '../updates/UpdateNotice.vue'
import PhoneLetters from './PhoneLetters.vue'

const props = defineProps<PhoneWorkspaceOptions>()
const {
  letterSync, letterVersion, lettersChanged,
  migrationSetup, migrateToGoogle,
  scanned, accountHint, clientId, paired, unlocked, connected, email, localOnly, localSetup, androidShell,
  busy, syncing, ready, supported, recovery, passphrase, confirmation, error, notice,
  pending, conflicts, lastSuccess, selected, entity, draft, editing, reviewed,
  resolutions, confirmed, applications, visible, reviews, entityLabels,
  refresh, perform, lock, connect, pair, connectAndPair, createLocal, unlock, sync,
  newRecord, edit, save, resolutionKey, resolve, selectResolution, title,
  setOptional, localDate, setDate
} = usePhoneWorkspace(props)
</script>

<template>
  <UpdateNotice v-if="androidShell" client="android" />
  <main>
    <header>
      <h1>{{ t('Your phone workspace') }}</h1>
      <div class="actions"><label class="phone-language"><span>{{ t('Language') }}</span><select :value="locale" @change="setLocale(($event.target as HTMLSelectElement).value)"><option v-for="language in languages" :key="language.value" :value="language.value">{{ language.label }}</option></select></label><button v-if="unlocked" @click="lock">{{ t('Lock') }}</button></div>
    </header>
    <p v-if="supported && !ready" class="shell" role="status">{{ t('Preparing the offline app. Keep this page open until installation completes.') }}</p>
    <p v-if="languageSaveError" role="status">{{ errorText(languageSaveError) }}</p>
    <p v-if="error" class="error" role="alert">{{ errorText(error) }}</p><p v-if="notice" class="notice" role="status">{{ messageText(notice) }}</p>
    <section v-if="supported && !paired && !scanned"><h2>{{ t('Start on this device') }}</h2><p>{{ t('Create a private workspace without signing in. You can connect it to your paired Google workspace later while retaining the original encrypted copy.') }}</p><p>{{ t('There is no backup yet. Clearing app data, uninstalling or losing the passphrase will lose these records.') }}</p><button v-if="!localSetup" @click="localSetup = true">{{ t('Create local workspace') }}</button><form v-else @submit.prevent="createLocal"><label>{{ t('Choose an offline unlock passphrase') }}<input v-model="passphrase" type="password" autocomplete="new-password" minlength="12" maxlength="1024" required /></label><label>{{ t('Confirm unlock passphrase') }}<input v-model="confirmation" type="password" autocomplete="new-password" minlength="12" maxlength="1024" required /></label><div class="actions"><button :disabled="busy">{{ t('Create workspace') }}</button><button type="button" @click="localSetup = false; passphrase = ''; confirmation = ''">{{ t('Cancel') }}</button></div></form></section>
    <section v-if="supported && !paired && !scanned && !androidShell"><h2>{{ t('Scan your desktop QR') }}</h2><p>{{ t('On desktop, open Settings → Phone and press Pair phone. Scan its private QR to connect automatically. If you just finished the private site\'s sign-in, scan that QR again.') }}</p></section>
    <component v-if="supported && !localOnly" :is="!paired && !scanned ? 'details' : 'div'">
    <summary v-if="!paired && !scanned">{{ androidShell ? t('Connect Google and pair with desktop') : t('Advanced manual recovery') }}</summary>
    <section v-if="supported && !scanned && (!paired || (unlocked && !connected))"><h2>{{ paired ? t('Google connection') : t('Pair with desktop') }}</h2>
      <details v-if="!androidShell"><summary>{{ t('Advanced connection settings') }}</summary><label>{{ t('Phone Web OAuth public client ID') }}<input v-model="clientId" :readonly="paired" autocomplete="off" spellcheck="false" /></label><p>{{ t('Use the same Google account as desktop. The Web client must be in the same Google Cloud project and allow this page’s HTTPS origin. Each device authorizes independently.') }}</p></details>
      <button :disabled="busy || (!androidShell && !clientId.trim())" @click="connect">{{ paired ? t('Connect and sync') : t('Connect Google for sync') }}</button>
    </section>
    <section v-if="supported && !paired"><h2 v-if="scanned">{{ t('Connect this phone') }}</h2><p v-if="scanned">{{ t('Desktop found · {p0}. Choose an offline passphrase, then connect. Google handles account approval.', { p0: accountHint }) }}</p><form @submit.prevent="scanned ? connectAndPair() : pair()"><label v-if="!scanned">{{ t('Desktop recovery export') }}<input v-model="recovery" type="password" autocomplete="off" spellcheck="false" required /></label><label>{{ t('Choose an offline unlock passphrase') }}<input v-model="passphrase" type="password" autocomplete="new-password" minlength="12" maxlength="1024" required /></label><label>{{ t('Confirm unlock passphrase') }}<input v-model="confirmation" type="password" autocomplete="new-password" minlength="12" maxlength="1024" required /></label><button :disabled="busy || (!scanned && !connected)">{{ scanned ? (busy ? t('Connecting…') : t('Connect and sync')) : t('Pair this phone') }}</button></form><p>{{ t('The passphrase protects encrypted browser storage. Keep your recovery export separately; Google sign-in cannot replace it.') }}</p></section>
    <section v-else-if="supported && !unlocked"><h2>{{ t('Unlock offline') }}</h2><p>{{ email }}</p><form @submit.prevent="unlock"><label>{{ t('Offline unlock passphrase') }}<input v-model="passphrase" type="password" autocomplete="current-password" required minlength="12" maxlength="1024" /></label><button :disabled="busy">{{ t('Unlock this phone') }}</button></form><p>{{ t('No internet connection or desktop is needed to unlock previously downloaded records.') }}</p></section>
    </component>
    <section v-if="supported && paired && !unlocked && localOnly"><h2>{{ t('Unlock offline') }}</h2><form @submit.prevent="unlock"><label>{{ t('Offline unlock passphrase') }}<input v-model="passphrase" type="password" autocomplete="current-password" required minlength="12" maxlength="1024" /></label><button :disabled="busy">{{ t('Unlock this phone') }}</button></form></section>
    <template v-if="unlocked">
      <section v-if="localOnly" aria-labelledby="local-heading"><h2 id="local-heading">{{ t('On this device') }}</h2><p>{{ t('This workspace is stored only on this device. Connect it to your paired Google workspace to synchronize records and letters.') }}</p><p>{{ t('There is no backup yet. Clearing app data, uninstalling or losing the passphrase will lose these records.') }}</p>
        <button v-if="!migrationSetup" :disabled="busy" @click="migrationSetup = true">{{ t('Connect this workspace to Google') }}</button>
        <form v-else @submit.prevent="migrateToGoogle">
          <p>{{ t('Records and letters are copied into a separate Google-backed vault. The original encrypted local copy is retained. The app switches only after synchronization succeeds.') }}</p>
          <label>{{ t('Desktop recovery export') }}<input v-model="recovery" type="password" autocomplete="off" required /></label>
          <label v-if="!androidShell">{{ t('Phone Web OAuth public client ID') }}<input v-model="clientId" required /></label>
          <label>{{ t('Choose an offline unlock passphrase') }}<input v-model="passphrase" type="password" autocomplete="new-password" minlength="12" maxlength="1024" required /></label>
          <label>{{ t('Confirm unlock passphrase') }}<input v-model="confirmation" type="password" autocomplete="new-password" minlength="12" maxlength="1024" required /></label>
          <div class="actions"><button :disabled="busy">{{ t('Connect Google and copy this workspace') }}</button><button type="button" :disabled="busy" @click="migrationSetup = false; passphrase = ''; confirmation = ''; recovery = ''">{{ t('Cancel') }}</button></div>
        </form>
      </section>
      <section v-else aria-labelledby="phone-sync-heading">
        <div class="sync-heading"><h2 id="phone-sync-heading">{{ t('Sync status') }}</h2><button :disabled="busy || syncing || !connected" @click="sync(true)">{{ syncing ? t('Syncing…') : t('Sync now') }}</button></div>
        <p aria-live="polite">{{ t('{p0} waiting to upload · {p1} need review', { p0: pending ?? 0, p1: conflicts ?? 0 }) }}</p>
        <details><summary>{{ t('Sync details') }}</summary>
          <p v-if="email">{{ email }}</p>
          <p>{{ lastSuccess ? t('Last completed check: {p0}', { p0: new Date(lastSuccess).toLocaleString(intlLocale) }) : t('No completed sync yet') }}</p>
          <p>{{ t('Sync runs while this app is open and unlocked. Closing the app preserves pending changes. This phone locks after five minutes without activity.') }}</p>
          <button :disabled="busy" @click="perform(refresh)">{{ t('Refresh local view') }}</button>
        </details>
      </section>
      <section><h2>{{ t('Applications and work') }}</h2><div class="new"><label>{{ t('New record type') }}<select v-model="entity" @change="editing = false"><option v-for="(label, value) in entityLabels" :key="value" :value="value">{{ t(label) }}</option></select></label><button :disabled="busy || (entity !== 'application' && !applications.length)" @click="newRecord">{{ t('Add record') }}</button></div>
        <form v-if="editing" @submit.prevent="save" class="editor"><h3>{{ selected ? t('Edit record') : t('Add record') }} · {{ t(entityLabels[entity]) }}</h3>
          <template v-if="entity === 'application'"><label>{{ t('Company') }}<input v-model="draft.company" required maxlength="300" /></label><label>{{ t('Job title') }}<input v-model="draft.job_title" required maxlength="300" /></label><label>{{ t('Date applied') }}<input v-model="draft.date_applied" type="date" required /></label><label>{{ t('Job URL') }}<input :value="draft.job_url ?? ''" type="url" maxlength="2048" @input="setOptional('job_url', $event)" /></label><label>{{ t('Email reference') }}<input :value="draft.email_reference ?? ''" maxlength="2048" @input="setOptional('email_reference', $event)" /></label><label>{{ t('Status') }}<select v-model="draft.status"><option value="SUBMITTED">{{ t('Submitted') }}</option><option value="INTERVIEW">{{ t('Interview') }}</option><option value="CLOSED">{{ t('Closed') }}</option></select></label><label>{{ t('Outcome') }}<select v-model="draft.outcome"><option :value="null">{{ t('None') }}</option><option value="SUCCESSFUL">{{ t('Successful') }}</option><option value="UNSUCCESSFUL">{{ t('Unsuccessful') }}</option><option value="WITHDRAWN">{{ t('Withdrawn') }}</option><option value="JOB_CANCELLED">{{ t('Job cancelled') }}</option><option value="GHOSTED">{{ t('Ghosted') }}</option></select></label></template>
          <template v-else><label>{{ t('Application') }}<select v-model="draft.application_id" :disabled="Boolean(selected)" required><option v-for="parent in applications" :key="parent.id" :value="parent.entityId">{{ parent.state.company }} · {{ parent.state.job_title }}</option></select></label>
            <template v-if="entity === 'task'"><label>{{ t('Task title') }}<input v-model="draft.title" maxlength="300" required /></label><label>{{ t('Task status') }}<select v-model="draft.status"><option value="PENDING">{{ t('Pending') }}</option><option value="COMPLETED">{{ t('Completed') }}</option><option value="CANCELLED">{{ t('Cancelled') }}</option></select></label><label>{{ t('Due at') }}<input :value="localDate(draft.due_at)" type="datetime-local" @input="setDate('due_at', $event)" /></label><label>{{ t('Completed at') }}<input :value="localDate(draft.completed_at)" type="datetime-local" @input="setDate('completed_at', $event)" /></label></template>
            <template v-if="entity === 'interview'"><label>{{ t('Scheduled at') }}<input :value="localDate(draft.scheduled_at)" type="datetime-local" required @input="setDate('scheduled_at', $event)" /></label><label>{{ t('Interview type') }}<select v-model="draft.type"><option value="PHONE">{{ t('Phone') }}</option><option value="HR">{{ t('HR') }}</option><option value="TECHNICAL">{{ t('Technical') }}</option><option value="ONSITE">{{ t('Onsite') }}</option><option value="FINAL">{{ t('Final') }}</option><option value="OTHER">{{ t('Other') }}</option></select></label><label>{{ t('Duration in minutes') }}<input :value="draft.duration ?? ''" type="number" min="1" @input="setOptional('duration', $event, true)" /></label></template>
            <template v-if="entity === 'followup'"><label>{{ t('Sequence number') }}<input v-model.number="draft.sequence_number" type="number" min="1" required /></label><label>{{ t('Due at') }}<input :value="localDate(draft.due_at)" type="datetime-local" required @input="setDate('due_at', $event)" /></label><label>{{ t('Follow-up status') }}<select v-model="draft.status"><option value="PREPARED">{{ t('Prepared') }}</option><option value="READY">{{ t('Ready') }}</option><option value="SENT">{{ t('Sent') }}</option></select></label><label>{{ t('Actually sent at') }}<input :value="localDate(draft.sent_at)" type="datetime-local" @input="setDate('sent_at', $event)" /></label><label v-if="draft.status === 'SENT'" class="check"><input v-model="reviewed" type="checkbox" /> {{ t('I confirm this follow-up was actually sent outside this app.') }}</label></template>
          </template>
          <label v-if="selected" class="check"><input v-model="draft.deleted" type="checkbox" /> {{ t('Mark this record deleted after saving') }}</label><div class="actions"><button :disabled="busy">{{ t('Save on this phone') }}</button><button type="button" @click="editing = false">{{ t('Cancel') }}</button></div>
        </form>
        <template v-else><p v-if="!visible.length">{{ localOnly ? t('No records yet. Add your first application.') : t('No downloaded records yet. Connect Google and sync.') }}</p><ul v-else class="records"><li v-for="row in visible" :key="row.id"><div><button class="record-title" :aria-label="t('Edit {p0}', { p0: title(row) })" :disabled="busy" @click="edit(row)"><strong>{{ title(row) }}</strong></button><p>{{ t(entityLabels[row.entity]) }}<template v-if="row.state.job_title"> · {{ row.state.job_title }}</template><template v-else-if="row.state.status"> · {{ messageText(String(row.state.status)) }}</template><template v-else-if="row.state.scheduled_at"> · {{ new Date(String(row.state.scheduled_at)).toLocaleString(intlLocale) }}</template><span v-if="row.reason"> · {{ t('Needs review') }}</span></p></div></li></ul></template>
      </section>
      <section v-for="row in reviews" :key="resolutionKey(row)" class="conflict"><h2>{{ t('Review conflict: {p0}', { p0: title(row) }) }}</h2><p>{{ row.reason ? messageText(row.reason.replaceAll('_', ' ')) : '' }}</p><details><summary>{{ t('Common ancestor and device proposals') }}</summary><pre>{{ row.base }}</pre><pre v-for="variant in row.variants" :key="variant.head">{{ variant }}</pre></details><label v-for="(_, field) in resolutions[resolutionKey(row)]" :key="field">{{ fieldLabel(String(field)) }}<select :value="JSON.stringify(resolutions[resolutionKey(row)]![field])" @change="selectResolution(row, String(field), $event)"><option v-if="field in row.base" :value="JSON.stringify(row.base[field])">{{ row.base[field] ?? t('Empty') }} {{ t('· common ancestor') }}</option><option v-for="variant in row.variants" :key="variant.head" :value="JSON.stringify(variant.state[field])">{{ variant.state[field] ?? t('Empty') }} · {{ variant.device_id.slice(0, 8) }}</option></select><input v-if="field === 'sequence_number'" v-model.number="resolutions[resolutionKey(row)]![field]" :aria-label="t('Reviewed sequence number')" type="number" min="1" @input="confirmed[resolutionKey(row)] = false" /></label><label class="check"><input v-model="confirmed[resolutionKey(row)]" type="checkbox" /> {{ t('I reviewed these values and their follow-up implications.') }}</label><button :disabled="busy || !confirmed[resolutionKey(row)]" @click="resolve(row)">{{ t('Save reviewed resolution') }}</button></section>
      <PhoneLetters v-if="letterSync" :engine="letterSync" :applications="applications" :local-only="localOnly" :version="letterVersion" @changed="lettersChanged" />
    </template>
    <footer><details><summary>{{ t('Storage and recovery') }}</summary><p v-if="ready && !androidShell">{{ t('Offline app installed. Add this page to your home screen.') }}</p><p>{{ t('Keep a separate desktop backup and recovery export. Browser storage can be cleared by the browser or device owner.') }}</p><p>{{ t('Motivation letters and their generation evidence synchronize encrypted when Google sync is connected. Contacts, notes and follow-up message bodies stay on their device. Follow-up state does not approve or send a message here.') }}</p></details></footer>
  </main>
</template>


<style scoped>
header h1 { margin: 0; }
.phone-language { display:flex; align-items:center; gap:8px; margin:0; }
.phone-language select { width:auto; margin:0; }
.sync-heading { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px; }
.sync-heading h2 { margin:0; }
summary { cursor:pointer; }
details + button, details button { margin-top:10px; }
footer { margin-top:18px; }
</style>
