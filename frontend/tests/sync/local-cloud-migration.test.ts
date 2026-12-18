import { expect, it, vi } from 'vitest'
import { IDBFactory } from 'fake-indexeddb'
import { IndexedReplicaStore } from '../../src/phone/core/storage'
import { PhoneSyncEngine } from '../../src/phone/core/engine'
import { PhoneLetterSync, standard64 } from '../../src/phone/core/letterSync'
import { migrateLocalWorkspace } from '../../src/phone/core/migrateLocal'
import type { PhoneRuntime } from '../../src/phone/runtime'
import type { Authorization } from '../../src/phone/core/auth'
import { fixture, Objects, passphrase, rootId, seeded } from './support'
const identity = { subject: fixture.crypto.subject, email: 'synthetic@example.invalid' }
function runtime(store: IndexedReplicaStore, compact: Objects, letters: Objects): PhoneRuntime {
  const engine = new PhoneSyncEngine(store, compact.remote())
  const auth: Authorization = { connect: async () => identity, identity: () => identity, token: () => 'synthetic', clear() {}, invalidate() {} }
  return { auth, engine, letters: new PhoneLetterSync(store, engine, letters.remote()), preload: async () => {} }
}
async function setup(id: string = crypto.randomUUID()) {
  const factory = new IDBFactory(), sourceStore = new IndexedReplicaStore(crypto.randomUUID(), factory)
  const cloud = await seeded(), letterCloud = new Objects(), source = runtime(sourceStore, new Objects(), new Objects())
  await source.engine.createLocal(passphrase)
  await source.engine.edit('application', id, { company: 'Original local company', job_title: 'Engineer', date_applied: '2026-12-17', job_url: 'https://example.test/local', status: 'SUBMITTED' })
  const file = await source.letters!.attach({ application_id: id, filename: 'local-letter.txt', content_base64: standard64(new TextEncoder().encode('Original local letter')), created_at: '2026-12-17T12:00:00Z' })
  await source.letters!.savePreferences({ apiKey: 'phone-local-provider-secret' })
  const targetStore = new IndexedReplicaStore('tracker-phone-cloud-' + fixture.crypto.workspace, factory), target = runtime(targetStore, cloud, letterCloud)
  return { source, sourceStore, target, targetStore, file, letterCloud, id }
}
it('copies records and letters to Google without rewriting the original encrypted vault', async () => {
  const value = await setup()
  try {
    const result = await migrateLocalWorkspace(value.source, value.sourceStore, value.target, value.targetStore, fixture.crypto.recovery, passphrase, identity, 'phone.apps.googleusercontent.com')
    expect(result).toMatchObject({ records: 1, letters: 1 })
    expect(await value.sourceStore.activeVault()).toBe('tracker-phone-cloud-' + fixture.crypto.workspace)
    expect((await value.sourceStore.metadata())?.subject).toBe('')
    expect((await value.source.engine.records())[0]?.state.company).toBe('Original local company')
    expect((await value.target.engine.records()).find(row => row.entityId === value.id)?.state.company).toBe('Original local company')
    expect((await value.target.letters!.list())[0]?.id).toBe(value.file.id)
    expect(await value.target.letters!.preferences()).toMatchObject({ apiKey: 'phone-local-provider-secret' })
    expect([...value.letterCloud.files.values()].map(item => new TextDecoder().decode(item.bytes)).join('')).not.toContain('phone-local-provider-secret')
  } finally { value.sourceStore.close(); value.targetStore.close() }
})
it('leaves the local vault active after a network failure and resumes the same migration safely', async () => {
  const value = await setup()
  try {
    value.letterCloud.offline = true
    await expect(migrateLocalWorkspace(value.source, value.sourceStore, value.target, value.targetStore, fixture.crypto.recovery, passphrase, identity, '')).rejects.toThrow()
    expect(await value.sourceStore.activeVault()).toBeUndefined()
    expect(await value.source.letters!.list()).toHaveLength(1)
    value.letterCloud.offline = false; value.target.engine.lock()
    await migrateLocalWorkspace(value.source, value.sourceStore, value.target, value.targetStore, fixture.crypto.recovery, passphrase, identity, '')
    expect(await value.target.letters!.list()).toHaveLength(1)
  } finally { value.sourceStore.close(); value.targetStore.close() }
})
it('rejects identity collisions before copying any local record into the Google workspace', async () => {
  const value = await setup(rootId)
  try {
    await expect(migrateLocalWorkspace(value.source, value.sourceStore, value.target, value.targetStore, fixture.crypto.recovery, passphrase, identity, '')).rejects.toThrow('conflicts')
    expect(await value.sourceStore.activeVault()).toBeUndefined()
    expect((await value.source.engine.records())[0]?.state.company).toBe('Original local company')
    expect(await value.target.letters!.list()).toHaveLength(0)
  } finally { value.sourceStore.close(); value.targetStore.close() }
})

it('does not activate or reopen a workspace after the user locks the phone during transfer', async () => {
  const value = await setup()
  try {
    const sync = value.target.letters!.sync.bind(value.target.letters!)
    let checks = 0
    vi.spyOn(value.target.letters!, 'sync').mockImplementation(async () => { await sync(); if (++checks === 2) value.source.engine.lock() })
    await expect(migrateLocalWorkspace(value.source, value.sourceStore, value.target, value.targetStore, fixture.crypto.recovery, passphrase, identity, '')).rejects.toThrow('locked')
    expect(await value.sourceStore.activeVault()).toBeUndefined()
    await value.source.engine.unlock(passphrase)
    expect((await value.source.engine.records())[0]?.state.company).toBe('Original local company')
  } finally { value.sourceStore.close(); value.targetStore.close(); vi.restoreAllMocks() }
})
