import { expect, it } from 'vitest'
import { IDBFactory } from 'fake-indexeddb'
import { IndexedReplicaStore } from '../../src/phone/core/storage'
import { encryptJson, keyFromBytes, wrapKey } from '../../src/phone/core/crypto'
import { PhoneSyncEngine } from '../../src/phone/core/engine'
import { PhoneLetterSync } from '../../src/phone/core/letterSync'
import { Objects, passphrase } from './support'
it('adds letter storage while preserving an encrypted workspace created by the previous APK', async () => {
  const factory = new IDBFactory(), name = crypto.randomUUID(), workspace = crypto.randomUUID(), device = crypto.randomUUID()
  const raw = crypto.getRandomValues(new Uint8Array(32)), key = await keyFromBytes(raw)
  const vault = await wrapKey(raw, passphrase, workspace), applicationId = crypto.randomUUID(), recordId = 'application:' + applicationId
  const value = { id: recordId, entity: 'application', entityId: applicationId, state: { company: 'Existing private company', job_title: 'Engineer', deleted: false }, heads: [], appliedHeads: [], base: {}, variants: [], reason: null, candidate: {} }
  const encrypted = await encryptJson(value, key, workspace + ':records:' + recordId)
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const request = factory.open(name, 1)
    request.onupgradeneeded = () => {
      request.result.createObjectStore('meta')
      for (const id of ['events', 'records', 'outbox', 'batches', 'inbox', 'receipts', 'sequences']) {
        const store = request.result.createObjectStore(id, { keyPath: 'id' })
        if (id === 'events') store.createIndex('record', 'record')
        if (id === 'records') { store.createIndex('parent', 'parent'); store.createIndex('pending', 'pending') }
      }
    }
    request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error)
  })
  await new Promise<void>((resolve, reject) => {
    const transaction = db.transaction(['meta', 'records'], 'readwrite')
    transaction.objectStore('meta').put({ version: 0, workspace, device, nextSequence: 1, subject: '', email: '', clientId: '', vault, cursor: null, lastSuccess: null, retryAt: 0, failures: 0, error: null }, 'workspace')
    transaction.objectStore('records').put({ id: recordId, encrypted, parent: '', pending: 0 })
    transaction.oncomplete = () => resolve(); transaction.onerror = () => reject(transaction.error)
  })
  db.close()
  const store = new IndexedReplicaStore(name, factory), engine = new PhoneSyncEngine(store, new Objects().remote())
  try {
    await engine.unlock(passphrase)
    expect((await engine.records())[0]?.state.company).toBe('Existing private company')
    const letters = new PhoneLetterSync(store, engine, new Objects().remote())
    expect(await letters.list()).toEqual([])
    await letters.savePreferences({ apiKey: 'secret-only-in-upgraded-vault' })
    expect((await engine.records())[0]?.state.company).toBe('Existing private company')
  } finally { store.close(); raw.fill(0) }
})
