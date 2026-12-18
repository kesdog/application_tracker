/** Copy into a separate paired vault; never delete or rewrite the original vault. */
import { canonical, requireValue, type Entity } from './protocol'
import { recoveryKey } from './crypto'
import type { IndexedReplicaStore } from './storage'
import type { PhoneRuntime } from '../runtime'
import type { LetterFile } from './letterSync'

export async function migrateLocalWorkspace(source: PhoneRuntime, sourceStore: IndexedReplicaStore, target: PhoneRuntime,
    targetStore: IndexedReplicaStore, recovery: string, passphrase: string, identity: { subject: string; email: string }, clientId: string) {
  const original = await sourceStore.metadata()
  requireValue(original && !original.subject && source.engine.unlocked, 'Unlock the local workspace before connecting it to Google.')
  const secret = await recoveryKey(recovery, identity.subject)
  const name = 'tracker-phone-cloud-' + secret.workspace; secret.raw.fill(0)
  const rows = (await source.engine.records()).filter(row => !row.state.deleted)
  requireValue(rows.every(row => !row.reason), 'Resolve local conflicts before connecting this workspace to Google.')
  const letters = source.letters ? await source.letters.list() : []
  const settings = source.letters ? await source.letters.preferences() : undefined
  requireValue(target.letters || (!letters.length && !settings), 'This phone version cannot transfer letters yet. The original local vault is preserved.')
  if (await targetStore.metadata()) await target.engine.unlock(passphrase)
  else await target.engine.pair(recovery, passphrase, identity, clientId)
  const metadata = await targetStore.metadata()
  requireValue(metadata?.workspace === secret.workspace && metadata.subject === identity.subject, 'The connected Google account does not match this workspace')
  await target.engine.sync(true); await target.letters?.sync()
  const remote = new Map((await target.engine.records()).map(row => [row.id, row]))
  // Validate every identity before editing the destination; uncertain retries are idempotent.
  for (const row of rows) {
    const existing = remote.get(row.id)
    requireValue(!existing || (!existing.reason && canonical(existing.state) === canonical(row.state)), 'A local record conflicts with the Google workspace. The original local vault is preserved.')
  }
  const existingLetters = new Map((await target.letters?.list() ?? []).map(row => [row.id, row]))
  for (const letter of letters) requireValue(!existingLetters.has(letter.id) || existingLetters.get(letter.id)!.digest === letter.digest, 'A local letter conflicts with the Google workspace. The original local vault is preserved.')
  const order: Record<Entity, number> = { application: 0, task: 1, interview: 2, followup: 3 }
  for (const row of rows.sort((a, b) => order[a.entity] - order[b.entity] || Number(a.state.sequence_number ?? 0) - Number(b.state.sequence_number ?? 0))) {
    if (!remote.has(row.id)) await target.engine.edit(row.entity, row.entityId, row.state)
  }
  for (const letter of letters) await target.letters?.attach(letter.payload as LetterFile, letter.id)
  if (settings) await target.letters?.savePreferences(settings)
  await target.engine.sync(true); await target.letters?.sync()
  requireValue(source.engine.unlocked, 'The phone was locked. The original local vault is preserved.')
  await sourceStore.activateVault(name)
  return { name, records: rows.length, letters: letters.length }
}
