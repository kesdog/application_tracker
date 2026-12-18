import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import type { PhoneLetterSync } from './core/letterSync'
import { migrateLocalWorkspace } from './core/migrateLocal'
import { recoveryKey } from './core/crypto'
import { createRuntime, type PhoneRuntime } from './runtime'
import { IndexedReplicaStore, type RecordState } from './core/storage'
import type { Entity, State } from './core/protocol'
import type { PairingHandoff } from './core/pairing'
import { t } from '../i18n'
import { interviewTypeMeta } from '../presentation/interviewPresentation'
import type { InterviewType } from '../api'

export interface PhoneWorkspaceOptions { takeHandoff?: () => PairingHandoff | undefined; pairingError?: string }

/** Owns the phone runtime, encrypted replica, activity timers and edit lifecycle. */
export function usePhoneWorkspace(props: PhoneWorkspaceOptions) {
  let incoming = props.takeHandoff?.()
  const scanned = ref(Boolean(incoming)), accountHint = ref(incoming?.email ?? '')
  let store = new IndexedReplicaStore()
  const clientId = ref(import.meta.env.VITE_PHONE_GOOGLE_CLIENT_ID ?? '')
  let runtime = createRuntime(store, clientId.value), configuredClient = clientId.value
  let migrationTarget: PhoneRuntime | undefined
  const letterSync = shallowRef<PhoneLetterSync | null>(null), letterVersion = ref(0)
  async function syncEngines(manual: boolean) { await runtime.engine.sync(manual); if (runtime.letters) await runtime.letters.sync() }
  const paired = ref(false), unlocked = ref(false), connected = ref(false), email = ref(''), busy = ref(false), syncing = ref(false), ready = ref(false)
  const localOnly = ref(false), localSetup = ref(false)
  const migrationSetup = ref(false)
  const androidShell = navigator.userAgent.includes('ApplicationTrackerAndroid/1')
  const supported = ref(true)
  const recovery = ref(incoming?.recovery ?? ''), passphrase = ref(''), confirmation = ref(''), error = ref(props.pairingError ?? ''), notice = ref(''), records = ref<RecordState[]>([])
  incoming = undefined
  const pending = ref<number | null>(null), conflicts = ref<number | null>(null), lastSuccess = ref<string | null>(null)
  const selected = ref<RecordState | null>(null), entity = ref<Entity>('application'), draft = ref<State>({}), editing = ref(false), reviewed = ref(false)
  const resolutions = ref<Record<string, State>>({}), confirmed = ref<Record<string, boolean>>({})
  const applications = computed(() => records.value.filter(row => row.entity === 'application' && !row.state.deleted && Object.keys(row.state).length))
  const visible = computed(() => records.value.filter(row => !row.state.deleted && Object.keys(row.state).length))
  const reviews = computed(() => records.value.filter(row => row.reason && row.heads.length && row.variants.length && !['missing_application', 'missing_ancestors'].includes(row.reason)))
  let debounce: ReturnType<typeof setTimeout> | undefined, inactivity: ReturnType<typeof setTimeout> | undefined, poll: ReturnType<typeof setInterval> | undefined
  let lastActivity = Date.now()
  function message(reason: unknown) { return reason instanceof Error ? reason.message : 'The operation could not complete. Local data was preserved.' }
  async function refresh() {
    const status = await runtime.engine.status()
    paired.value = status.paired; unlocked.value = status.unlocked; pending.value = status.pending; conflicts.value = status.conflicts; lastSuccess.value = status.lastSuccess
    error.value = status.error ?? ''; syncing.value = runtime.engine.syncing
    if (status.unlocked) records.value = await runtime.engine.records()
    else records.value = []
    letterSync.value = status.unlocked ? runtime.letters ?? null : null
    if (status.unlocked && runtime.letters) pending.value = (status.pending ?? 0) + await runtime.letters.pending()
    letterVersion.value++
    const next: Record<string, State> = {}, checks: Record<string, boolean> = {}
    for (const row of reviews.value) {
      const key = row.id + ':' + row.heads.join(',')
      next[key] = resolutions.value[key] ?? { ...row.variants[0]!.state }; checks[key] = Boolean(confirmed.value[key])
    }
    resolutions.value = next; confirmed.value = checks
  }
  async function perform(action: () => Promise<void>) {
    busy.value = true; error.value = ''; notice.value = ''
    try { await action() } catch (reason) { error.value = message(reason) }
    finally { busy.value = false; syncing.value = runtime.engine.syncing }
  }
  function activity() {
    lastActivity = Date.now()
    clearTimeout(inactivity)
    if (runtime.engine.unlocked) inactivity = setTimeout(lock, 5 * 60_000)
  }
  function lock() {
    migrationTarget?.engine.lock()
    clearTimeout(debounce); clearTimeout(inactivity); runtime.engine.lock(); runtime.auth.clear()
    unlocked.value = false; connected.value = false; records.value = []; selected.value = null; draft.value = {}; editing.value = false
    resolutions.value = {}; confirmed.value = {}; passphrase.value = ''; confirmation.value = ''; recovery.value = ''; pending.value = null; conflicts.value = null
    scanned.value = false
    letterSync.value = null
  }
  async function connectIdentity() {
    if (configuredClient !== clientId.value.trim()) { runtime.engine.lock(); runtime.auth.clear(); configuredClient = clientId.value.trim(); runtime = createRuntime(store, configuredClient) }
    const identity = await runtime.auth.connect(accountHint.value ? { prompt: '', loginHint: accountHint.value } : undefined), meta = await store.metadata()
    if (meta && identity.subject !== meta.subject) { runtime.auth.clear(); throw new Error('Choose the Google account used when pairing this workspace.') }
    connected.value = true; email.value = identity.email; notice.value = 'Google connected for this session. Access tokens stay in memory.'
  }
  function connect() { return perform(async () => {
    await connectIdentity()
    if (runtime.engine.unlocked) { await syncEngines(true); await refresh(); notice.value = 'Two-way sync is ready.' }
  }) }
  async function enroll() {
    try {
      if (passphrase.value.length < 12 || passphrase.value.length > 1024) throw new Error('Use an unlock passphrase of at least 12 characters')
      if (passphrase.value !== confirmation.value) throw new Error('The unlock passphrases do not match.')
      const identity = runtime.auth.identity(); if (!identity) throw new Error('Connect Google before pairing.')
      await runtime.engine.pair(recovery.value, passphrase.value, identity, clientId.value.trim())
      recovery.value = ''; await refresh(); activity(); notice.value = 'Paired. Sync now to download your workspace.'
      navigator.storage?.persist?.().catch(() => false)
    } finally { passphrase.value = ''; confirmation.value = '' }
  }
  function pair() { return perform(enroll) }
  function connectAndPair() { return perform(async () => {
    try {
      // Validate before requesting a popup; no enrollment until verified Google identity.
      if (passphrase.value.length < 12 || passphrase.value.length > 1024) throw new Error('Use an unlock passphrase of at least 12 characters')
      if (passphrase.value !== confirmation.value) throw new Error('The unlock passphrases do not match.')
      if (!connected.value) await connectIdentity()
      await enroll(); scanned.value = false
      await syncEngines(true); await refresh(); notice.value = 'Phone connected. Two-way sync is ready.'
    } finally { passphrase.value = ''; confirmation.value = '' }
  }) }
  function createLocal() { return perform(async () => {
    try {
      if (passphrase.value !== confirmation.value) throw new Error('The unlock passphrases do not match.')
      await runtime.engine.createLocal(passphrase.value)
      localOnly.value = true; localSetup.value = false; await refresh(); activity()
      notice.value = 'Local workspace created. Your records stay on this device.'
      navigator.storage?.persist?.().catch(() => false)
    } finally { passphrase.value = ''; confirmation.value = '' }
  }) }
  function migrateToGoogle() { return perform(async () => {
    let targetStore: IndexedReplicaStore | undefined, target: ReturnType<typeof createRuntime> | undefined
    try {
      if (editing.value) throw new Error(t('Save or cancel the open record before connecting to Google.'))
      if (passphrase.value.length < 12 || passphrase.value.length > 1024) throw new Error('Use an unlock passphrase of at least 12 characters')
      if (passphrase.value !== confirmation.value) throw new Error('The unlock passphrases do not match.')
      const identity = await runtime.auth.connect()
      const secret = await recoveryKey(recovery.value, identity.subject), name = 'tracker-phone-cloud-' + secret.workspace; secret.raw.fill(0)
      targetStore = new IndexedReplicaStore(name)
      target = createRuntime(targetStore, clientId.value.trim(), runtime.auth)
      migrationTarget = target
      const result = await migrateLocalWorkspace(runtime, store, target, targetStore, recovery.value, passphrase.value, identity, clientId.value.trim())
      const keepUnlocked = runtime.engine.unlocked
      const originalStore = store
      runtime.engine.lock(); originalStore.close()
      if (!keepUnlocked) { target.engine.lock(); target.auth.clear() }
      store = targetStore; runtime = target; targetStore = undefined; target = undefined
      localOnly.value = false; migrationSetup.value = false; connected.value = keepUnlocked; email.value = identity.email; accountHint.value = identity.email
      editing.value = false; selected.value = null; draft.value = {}
      await refresh(); if (keepUnlocked) activity(); notice.value = t('Connected to Google. {p0} records and {p1} letters copied; the original encrypted local vault is preserved.', { p0: result.records, p1: result.letters })
    } finally { migrationTarget = undefined; target?.engine.lock(); targetStore?.close(); passphrase.value = ''; confirmation.value = ''; recovery.value = '' }
  }) }
  function unlock() { return perform(async () => {
    try { await runtime.engine.unlock(passphrase.value); await refresh(); activity(); notice.value = 'Unlocked locally. You can edit offline.' }
    finally { passphrase.value = '' }
  }) }
  async function sync(manual = true) {
    if (!runtime.engine.unlocked || runtime.engine.syncing) return
    syncing.value = true; error.value = ''
    try { await syncEngines(manual); await refresh(); notice.value = 'Sync completed.' }
    catch (reason) { if (runtime.engine.unlocked) { await refresh(); error.value ||= message(reason) } }
    finally { syncing.value = false; if (!runtime.auth.identity()) connected.value = false }
  }
  function resumed() {
    if (document.visibilityState !== 'visible' || !runtime.engine.unlocked) return
    if (Date.now() - lastActivity >= 5 * 60_000) { lock(); return }
    if (connected.value) void sync(false)
  }
  function saveSoon() { clearTimeout(debounce); if (connected.value) debounce = setTimeout(() => { if (document.visibilityState === 'visible') void sync(false) }, 3000) }
  async function lettersChanged() { await refresh(); saveSoon() }
  function newRecord() {
    selected.value = null; editing.value = true; reviewed.value = false
    const parent = applications.value[0]?.entityId ?? ''
    const defaults: Record<Entity, State> = {
      application: { company: '', job_title: '', date_applied: new Date().toISOString().slice(0, 10), job_url: '', email_reference: null, status: 'SUBMITTED', outcome: null, deleted: false },
      task: { application_id: parent, title: '', status: 'PENDING', due_at: null, completed_at: null, deleted: false },
      interview: { application_id: parent, scheduled_at: '', type: 'HR', duration: null, deleted: false },
      followup: { application_id: parent, sequence_number: Math.max(0, ...records.value.filter(row => row.entity === 'followup' && row.state.application_id === parent).map(row => Number(row.state.sequence_number))) + 1,
        due_at: '', status: 'PREPARED', sent_at: null, archived_at: null, snoozed_until: null, parent_followup_id: null, is_automatic: false, deleted: false },
    }
    draft.value = defaults[entity.value]
  }
  function edit(row: RecordState) { selected.value = JSON.parse(JSON.stringify(row)); entity.value = row.entity; draft.value = { ...row.state }; editing.value = true; reviewed.value = false }
  function save() { return perform(async () => {
    if (entity.value === 'followup' && draft.value.status === 'SENT' && !reviewed.value) throw new Error('Confirm that this message was actually sent before recording SENT.')
    await runtime.engine.edit(entity.value, selected.value?.entityId ?? crypto.randomUUID(), draft.value, selected.value?.heads ?? [])
    editing.value = false; draft.value = {}; selected.value = null; await refresh(); activity(); saveSoon(); notice.value = 'Saved on this phone. Pending edits survive closing the app.'
  }) }
  function resolutionKey(row: RecordState) { return row.id + ':' + row.heads.join(',') }
  function resolve(row: RecordState) { return perform(async () => {
    const key = resolutionKey(row); if (!confirmed.value[key]) return
    await runtime.engine.edit(row.entity, row.entityId, resolutions.value[key]!, row.heads, true)
    await refresh(); activity(); saveSoon(); notice.value = 'Reviewed resolution saved locally.'
  }) }
  function selectResolution(row: RecordState, field: string, event: Event) {
    const key = resolutionKey(row); resolutions.value[key]![field] = JSON.parse((event.target as HTMLSelectElement).value); confirmed.value[key] = false
  }
  const entityLabels: Record<Entity, string> = { application: 'Application', task: 'Task', interview: 'Interview', followup: 'Follow-up' }
  function title(row: RecordState) {
    if (row.entity === 'interview') return interviewTypeMeta[row.state.type as InterviewType]?.label ?? t('Interview')
    return String(row.state.company ?? row.state.title ?? t('Follow-up #{p0}', { p0: row.state.sequence_number }))
  }
  function setOptional(field: string, event: Event, number = false) { const value = (event.target as HTMLInputElement).value; draft.value[field] = value ? number ? Number(value) : value : null }
  function localDate(value: State[string] | undefined) {
    if (!value) return ''
    const date = new Date(String(value)); return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
  }
  function setDate(field: string, event: Event) { const value = (event.target as HTMLInputElement).value; draft.value[field] = value ? new Date(value).toISOString() : null }
  watch(() => [draft.value.status, draft.value.sent_at], () => { reviewed.value = false })
  function shellStatus() { ready.value = androidShell || (navigator.serviceWorker?.controller?.scriptURL.endsWith('/phone/sw.js') ?? false) }
  onMounted(async () => {
    if (!window.isSecureContext || !globalThis.indexedDB || !globalThis.crypto?.subtle || !globalThis.CompressionStream || !globalThis.DecompressionStream) {
      supported.value = false; error.value = 'This phone app needs HTTPS, IndexedDB, Web Crypto and gzip streams. Open it in a current Android Chrome or iPhone Safari browser with browser storage enabled.'; return
    }
    try {
      const active = await store.activeVault()
      if (active) { store.close(); store = new IndexedReplicaStore(active); runtime = createRuntime(store, clientId.value) }
      const meta = await store.metadata(); if (meta) { recovery.value = ''; scanned.value = false; localOnly.value = !meta.subject; clientId.value = meta.clientId; configuredClient = meta.clientId; email.value = meta.email; accountHint.value = meta.email; runtime = createRuntime(store, meta.clientId) }
      await refresh(); if (props.pairingError) error.value = props.pairingError
      if (androidShell) ready.value = true
      else if ('serviceWorker' in navigator) { navigator.serviceWorker.addEventListener('controllerchange', shellStatus); await navigator.serviceWorker.register('/phone/sw.js', { scope: '/phone/' }); shellStatus() }
    } catch (reason) { error.value = message(reason) }
    if (navigator.onLine && !androidShell) void runtime.preload().catch(() => {})
    window.addEventListener('online', resumed); window.addEventListener('pagehide', lock); window.addEventListener('pageshow', shellStatus)
    document.addEventListener('visibilitychange', resumed); document.addEventListener('pointerdown', activity); document.addEventListener('keydown', activity)
    poll = setInterval(resumed, 5 * 60_000)
  })
  onBeforeUnmount(() => {
    lock(); store.close(); clearInterval(poll)
    window.removeEventListener('online', resumed); window.removeEventListener('pagehide', lock); window.removeEventListener('pageshow', shellStatus)
    document.removeEventListener('visibilitychange', resumed); document.removeEventListener('pointerdown', activity); document.removeEventListener('keydown', activity)
    navigator.serviceWorker?.removeEventListener('controllerchange', shellStatus)
  })

  return {
    letterSync, letterVersion, lettersChanged,
    migrationSetup, migrateToGoogle,
    scanned, accountHint, clientId, paired, unlocked, connected, email, localOnly, localSetup, androidShell,
  busy, syncing, ready, supported, recovery, passphrase, confirmation, error, notice,
  pending, conflicts, lastSuccess, selected, entity, draft, editing, reviewed,
  resolutions, confirmed, applications, visible, reviews, entityLabels,
  refresh, perform, lock, connect, pair, connectAndPair, createLocal, unlock, sync,
  newRecord, edit, save, resolutionKey, resolve, selectResolution, title,
  setOptional, localDate, setDate
  }
}
