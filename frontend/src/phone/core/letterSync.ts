/** Immutable letter versions; same authenticated envelope as Python's extended sync. */
import { canonical, exact, object, requireValue, uuid } from './protocol'
import { decode64, encode64, hashJson, transform } from './crypto'
import type { ReplicaStore } from './storage'
import type { PhoneSyncEngine } from './engine'
import type { SyncTransport } from './drive'

export const LETTER_PREFIX = 'tracker-letters-v1-'
export type LetterKind = 'document' | 'letter_template' | 'letter_context'
export interface LetterFile { application_id: string; filename: string; content_base64: string; created_at: string }
export interface LetterObject { id: string; kind: LetterKind; payload: Record<string, any>; digest: string }
const encoder = new TextEncoder(), decoder = new TextDecoder('utf-8', { fatal: true })
const MAX_FILE = 2 * 1024 * 1024
export function standard64(raw: Uint8Array) { return encode64(raw).replaceAll('-', '+').replaceAll('_', '/') + '='.repeat((4 - encode64(raw).length % 4) % 4) }
export function decodeStandard64(value: string) {
  requireValue(typeof value === 'string' && /^[A-Za-z0-9+/]+={0,2}$/.test(value) && value.length <= Math.ceil(MAX_FILE / 3) * 4)
  return Uint8Array.from(atob(value), c => c.charCodeAt(0))
}
export function validateLetter(kind: LetterKind, input: unknown): Record<string, any> {
  const value = object(input)
  requireValue(['document', 'letter_template', 'letter_context'].includes(kind))
  requireValue(typeof value.created_at === 'string' && Number.isFinite(Date.parse(value.created_at)))
  if (kind === 'document') {
    exact(value, ['application_id', 'filename', 'content_base64', 'created_at']); uuid(value.application_id)
    requireValue(typeof value.filename === 'string' && value.filename.length <= 500 && !/[\\/\x00-\x1f<>:"|?*]/.test(value.filename) && /\.(pdf|txt)$/i.test(value.filename))
    const raw = decodeStandard64(value.content_base64); requireValue(raw.length > 0 && raw.length <= MAX_FILE)
    requireValue(/\.txt$/i.test(value.filename) || decoder.decode(raw.slice(0, 5)) === '%PDF-')
  } else if (kind === 'letter_template') {
    exact(value, ['created_at', 'template', 'signature', 'language', 'tone', 'resume'])
    requireValue(Object.values(value).every(item => typeof item === 'string') && encoder.encode(canonical(value)).length <= 256 * 1024)
    for (const [field, limit] of Object.entries({ created_at: 80, template: 30000, signature: 3000, language: 80, tone: 120, resume: 20000 })) requireValue(value[field].length <= limit)
  } else {
    exact(value, ['application_id', 'created_at', 'application', 'documents']); uuid(value.application_id)
    exact(object(value.application), ['company', 'job_title', 'description', 'requirements', 'language'])
    requireValue(Object.values(value.application).every(item => item === null || typeof item === 'string') && Array.isArray(value.documents) && value.documents.length <= 6 && encoder.encode(canonical(value)).length <= 1024 * 1024)
    for (const [field, limit] of Object.entries({ company: 300, job_title: 300, description: 30000, requirements: 30000, language: 80 })) requireValue((value.application[field] ?? '').length <= limit)
    for (const item of value.documents) { exact(object(item), ['filename', 'text']); requireValue(typeof item.filename === 'string' && item.filename.length <= 500 && typeof item.text === 'string' && item.text.length <= 20000) }
  }
  return value
}
export async function sealLetter(id: string, kind: LetterKind, payload: unknown, key: CryptoKey, workspace: string): Promise<Uint8Array<ArrayBuffer>> {
  uuid(id); uuid(workspace); validateLetter(kind, payload)
  const header = { version: 2, workspace_id: workspace, object_id: id, entity_id: id, kind, public: kind === 'document' ? { type: 'COVER_LETTER', deleted: false } : {} }
  const nonce = crypto.getRandomValues(new Uint8Array(12))
  const encrypted = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce, additionalData: encoder.encode(canonical(header)) }, key, await transform(encoder.encode(canonical(payload))))
  return encoder.encode(canonical({ header, nonce: encode64(nonce), ciphertext: encode64(new Uint8Array(encrypted)) }))
}
export async function openLetter(raw: Uint8Array, key: CryptoKey, workspace: string): Promise<LetterObject> {
  requireValue(raw.length <= 5 * 1024 * 1024, 'Encrypted letter exceeds the size limit')
  const value = object(JSON.parse(decoder.decode(raw))); exact(value, ['header', 'nonce', 'ciphertext'])
  const header = object(value.header); exact(header, ['version', 'workspace_id', 'object_id', 'entity_id', 'kind', 'public'])
  uuid(header.object_id); requireValue(header.version === 2 && header.workspace_id === workspace && header.object_id === header.entity_id)
  requireValue(canonical(header.public) === canonical(header.kind === 'document' ? { type: 'COVER_LETTER', deleted: false } : {}))
  const zipped = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: decode64(value.nonce), additionalData: encoder.encode(canonical(header)) }, key, decode64(value.ciphertext))
  const payload = validateLetter(header.kind, JSON.parse(decoder.decode(await transform(new Uint8Array(zipped), true, 4 * 1024 * 1024))))
  return { id: header.object_id, kind: header.kind, payload, digest: await hashJson(payload) }
}
export class PhoneLetterSync {
  private running = false
  constructor(readonly store: ReplicaStore, private readonly compact: PhoneSyncEngine, private readonly transport: SyncTransport) {}
  private async meta() { const meta = await this.store.metadata(); requireValue(meta && this.compact.unlocked, 'Unlock this device first'); return meta }
  async list() { await this.meta(); return this.store.all<LetterObject>('letters') }
  async contexts() { await this.meta(); return this.store.all<LetterObject>('letterContexts') }
  async pending() { return this.compact.unlocked ? (await this.store.all('letterOutbox')).length : 0 }
  async attach(payload: LetterFile, id: string = crypto.randomUUID()) {
    validateLetter('document', payload)
    uuid(id)
    const meta = await this.meta(), value: LetterObject = { id, kind: 'document', payload, digest: await hashJson(payload) }
    const existing = await this.store.read<LetterObject>('letters', id)
    requireValue(!existing || existing.digest === value.digest, 'A letter version ID was reused with different contents')
    if (existing) return existing
    const bytes = await sealLetter(id, 'document', payload, this.compact.letterKey, meta.workspace)
    await this.store.commit(meta, meta, [{ store: 'letters', id, value, parent: payload.application_id }, { store: 'letterOutbox', id, value: { id, bytes: encode64(bytes) } }])
    return value
  }
  async preferences<T>() { await this.meta(); return this.store.read<T>('letterPreferences', 'ai') }
  async savePreferences(value: unknown) { const meta = await this.meta(); await this.store.commit(meta, meta, [{ store: 'letterPreferences', id: 'ai', value }]) }
  async sync() {
    if (this.running) return
    this.running = true
    try {
      const initial = await this.meta(); requireValue(initial.subject && this.transport.identity() === initial.subject, 'Connect the pairing Google account first')
      for (const file of await this.transport.list()) {
        requireValue(this.transport.identity() === initial.subject, 'Connect the pairing Google account first')
        if (await this.store.read('letterInbox', file.id)) continue
        requireValue(Number(file.size ?? 0) <= 5 * 1024 * 1024)
        const bytes = await this.transport.download(file.id)
        if (JSON.parse(decoder.decode(bytes)).header?.workspace_id !== initial.workspace) continue
        const value = await openLetter(bytes, this.compact.letterKey, initial.workspace)
        const store = value.kind === 'document' ? 'letters' : 'letterContexts'
        const existing = await this.store.read<LetterObject>(store, value.id)
        requireValue(!existing || existing.digest === value.digest, 'A letter version ID was reused with different contents')
        const meta = await this.meta()
        await this.store.commit(meta, meta, [{ store, id: value.id, value, parent: value.payload.application_id },
          { store: 'letterInbox', id: file.id, value: true }, { store: 'letterOutbox', id: value.id }])
      }
      for (const value of await this.store.all<{ id: string; bytes: string }>('letterOutbox')) {
        requireValue(this.transport.identity() === initial.subject, 'Connect the pairing Google account first')
        await this.meta(); await this.transport.upload(value.id, decode64(value.bytes))
        const meta = await this.meta(); await this.store.commit(meta, meta, [{ store: 'letterOutbox', id: value.id }])
      }
    } finally { this.running = false }
  }
}
