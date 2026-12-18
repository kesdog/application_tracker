import { expect, it } from 'vitest'
import { spawnSync } from 'node:child_process'
import { resolve } from 'node:path'
import { decode64, extendedKey } from '../../src/phone/core/crypto'
import { openLetter, PhoneLetterSync, sealLetter, standard64 } from '../../src/phone/core/letterSync'
import { cleanLetterText, letterPdf } from '../../src/phone/letterFiles'
import { fixture, paired, rootId, seeded, Objects, passphrase } from './support'

const payload = () => ({ application_id: rootId, filename: 'Private letter.txt', content_base64: standard64(new TextEncoder().encode('Private motivation letter for Acme')), created_at: '2026-12-17T12:00:00Z' })
function python(data: Record<string, unknown>) {
  const executable = resolve('..', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
  const result = spawnSync(executable, ['-X', 'utf8', 'backend/tests/sync/letter_bridge.py'], { cwd: resolve('..'), input: JSON.stringify({ workspace: fixture.crypto.workspace, key: fixture.crypto.key, ...data }), encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 })
  expect(result.status, result.stderr).toBe(0)
  return JSON.parse(result.stdout)
}
it('authenticates letter envelopes in both directions with the production Python implementation', async () => {
  const key = await extendedKey(decode64(fixture.crypto.key), fixture.crypto.workspace), id = crypto.randomUUID()
  const raw = await sealLetter(id, 'document', payload(), key, fixture.crypto.workspace)
  const decoded = python({ action: 'decode', bytes: Buffer.from(raw).toString('base64') })
  expect(decoded.payload.filename).toBe('Private letter.txt')
  const encoded = python({ action: 'encode', id, kind: 'document', payload: payload() })
  expect((await openLetter(new Uint8Array(Buffer.from(encoded.bytes, 'base64')), key, fixture.crypto.workspace)).payload).toEqual(payload())
  const tampered = JSON.parse(new TextDecoder().decode(raw)); tampered.header.entity_id = crypto.randomUUID()
  await expect(openLetter(new TextEncoder().encode(JSON.stringify(tampered)), key, fixture.crypto.workspace)).rejects.toThrow()
  await expect(openLetter(raw, key, crypto.randomUUID())).rejects.toThrow()
}, 30000)

it('keeps offline letter versions and provider secrets encrypted locally and retries an uncertain upload', async () => {
  const compact = await seeded(), left = await paired(compact), right = await paired(compact)
  const cloud = new Objects(), a = new PhoneLetterSync(left.store, left.engine, cloud.remote()), b = new PhoneLetterSync(right.store, right.engine, cloud.remote())
  try {
    const first = await a.attach(payload())
    await a.savePreferences({ provider: 'chatgpt', apiKey: 'secret-only-on-phone', model: 'gpt-test' })
    expect(await a.pending()).toBe(1)
    const compactCount = compact.files.size
    cloud.loseResponse = true
    await expect(a.sync()).rejects.toThrow()
    const before = cloud.files.size
    await a.sync(); await b.sync()
    expect(cloud.files.size).toBe(before)
    expect((await b.list())[0]?.id).toBe(first.id)
    expect(await b.preferences()).toBeUndefined()
    const wire = [...cloud.files.values()].map(item => new TextDecoder().decode(item.bytes)).join('')
    expect(wire).not.toContain('Private letter'); expect(wire).not.toContain('secret-only-on-phone')
    expect(compact.files.size).toBe(compactCount)
    await b.attach({ ...payload(), filename: 'Phone revision.txt', content_base64: standard64(new TextEncoder().encode('Another version')) })
    await b.sync(); await a.sync()
    expect(await a.list()).toHaveLength(2)
    left.engine.lock()
    await expect(a.list()).rejects.toThrow('Unlock')
    await left.engine.unlock(passphrase)
    expect(await a.list()).toHaveLength(2)
    expect(await a.preferences()).toMatchObject({ apiKey: 'secret-only-on-phone' })
  } finally { left.store.close(); right.store.close() }
})

it('builds text-only PDFs and keeps unsupported scripts available through TXT', async () => {
  expect(cleanLetterText('Bonjour\x00\u202e\r\nAlex')).toBe('Bonjour\nAlex')
  const raw = await letterPdf('Bonjour,\n\nJe souhaite rejoindre votre équipe.\n\nAlex')
  expect(new TextDecoder().decode(raw.slice(0, 5))).toBe('%PDF-')
  const text = new TextDecoder().decode(raw)
  expect(text).not.toContain('/JavaScript'); expect(text).not.toContain('/Launch'); expect(text).not.toContain('/EmbeddedFiles')
  await expect(letterPdf('你好')).rejects.toThrow('Save as text')
})
