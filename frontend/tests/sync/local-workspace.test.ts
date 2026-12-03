import { expect, it } from 'vitest'
import { IDBFactory } from 'fake-indexeddb'
import { PhoneSyncEngine } from '../../src/phone/core/engine'
import { IndexedReplicaStore } from '../../src/phone/core/storage'
import { Objects, passphrase } from './support'

it('creates an encrypted local workspace, persists an edit and never contacts Drive', async () => {
  const factory = new IDBFactory(), name = crypto.randomUUID(), remote = new Objects()
  const store = new IndexedReplicaStore(name, factory), engine = new PhoneSyncEngine(store, remote.remote())
  await engine.createLocal(passphrase)
  const id = crypto.randomUUID()
  await engine.edit('application', id, { company: 'Example', job_title: 'Developer', date_applied: '2026-12-03', job_url: 'https://example.test/job', status: 'SUBMITTED' })
  await expect(engine.sync(true)).rejects.toThrow('cannot sync yet')
  expect(remote.calls).toEqual([])
  engine.lock()
  await expect(engine.unlock('wrong synthetic passphrase')).rejects.toThrow('Unable to unlock')
  await engine.unlock(passphrase)
  expect((await engine.records())[0]?.state.company).toBe('Example')
  await expect(engine.createLocal(passphrase)).rejects.toThrow('already has a workspace')
  store.close()
})
