// @vitest-environment jsdom
import '../support/browser'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { IDBFactory } from 'fake-indexeddb'
import { Blob as NodeBlob } from 'node:buffer'
import PhoneLetters from '../../src/phone/PhoneLetters.vue'
import { PhoneLetterSync } from '../../src/phone/core/letterSync'
import { IndexedReplicaStore, type RecordState } from '../../src/phone/core/storage'
import { PhoneSyncEngine } from '../../src/phone/core/engine'
import { Objects, passphrase } from './support'
enableAutoUnmount(afterEach)
afterEach(() => vi.unstubAllGlobals())
it('attaches letters offline and refreshes cloud versions without discarding the editor draft', async () => {
  vi.stubGlobal('Blob', NodeBlob)
  const store = new IndexedReplicaStore(crypto.randomUUID(), new IDBFactory()), compact = new PhoneSyncEngine(store, new Objects().remote())
  await compact.createLocal(passphrase)
  const id = crypto.randomUUID()
  await compact.edit('application', id, { company: 'Acme', job_title: 'Developer', date_applied: '2026-12-17', job_url: 'https://example.test/job', status: 'SUBMITTED' })
  const engine = new PhoneLetterSync(store, compact, new Objects().remote())
  try {
    const wrapper = mount(PhoneLetters, { props: { engine, applications: await compact.records(), localOnly: true, version: 1 } })
    await flushPromises()
    await vi.waitFor(() => expect(wrapper.find('textarea[aria-label="Motivation letter"]').exists()).toBe(true))
    await vi.waitFor(() => expect(wrapper.get('section').attributes('aria-busy')).toBe('false'))
    const textarea = () => wrapper.get<HTMLTextAreaElement>('textarea[aria-label="Motivation letter"]')
    await textarea().setValue('My reviewed private letter')
    const attach = wrapper.findAll('button').find(button => button.text() === 'Attach as TXT')!
    expect(attach.attributes('disabled')).toBeUndefined()
    await attach.trigger('click'); await flushPromises()
    await vi.waitFor(() => { if (wrapper.find('[role="alert"]').exists()) throw new Error(wrapper.get('[role="alert"]').text()); expect(wrapper.emitted('changed')).toHaveLength(1) })
    expect(await engine.list()).toHaveLength(1)
    expect(wrapper.emitted('changed')).toHaveLength(1)
    await textarea().setValue('Another unsaved draft')
    await wrapper.setProps({ version: 2 }); await flushPromises()
    expect(textarea().element.value).toBe('Another unsaved draft')
    expect(wrapper.text()).toContain('motivation-letter.txt')
  } finally { store.close() }
})
