import { expect, it, vi } from 'vitest'
import { androidFetch, AndroidNativeApi, type AndroidMessagePort } from '../../src/android/nativeApi'

class Port implements AndroidMessagePort {
  onmessage: AndroidMessagePort['onmessage'] = null
  sent: any[] = []
  postMessage(message: string) { this.sent.push(JSON.parse(message)) }
  reply(message: unknown) { this.onmessage?.({ data: JSON.stringify(message) } as MessageEvent<string>) }
}

it('chunks binary requests, reconstructs the native response and keeps other origins separate', async () => {
  const port = new Port(), api = new AndroidNativeApi(port), fallback = vi.fn().mockResolvedValue(new Response('asset'))
  const request = androidFetch(api, 'https://appassets.androidplatform.net', fallback)
  const bytes = new Uint8Array(100_000).fill(173)
  const response = request('/api/applications?sort=new', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: bytes })
  await vi.waitFor(() => expect(port.sent.at(-1)?.type).toBe('end'))
  const start = port.sent[0], chunks = port.sent.filter(item => item.type === 'chunk')
  expect(start).toMatchObject({ method: 'POST', target: '/api/applications?sort=new', contentType: 'application/octet-stream', parts: 3 })
  expect(chunks.every(item => item.data.length <= 65536)).toBe(true)
  expect(atob(chunks.map(item => item.data).join('')).length).toBe(bytes.length)
  port.reply({ type: 'response', id: start.id, status: 201, headers: [['content-type', 'application/json']], parts: 1 })
  port.reply({ type: 'chunk', id: start.id, index: 0, data: btoa('{"saved":true}') })
  port.reply({ type: 'end', id: start.id })
  expect(await (await response).json()).toEqual({ saved: true })
  expect(await (await request('https://example.test/asset')).text()).toBe('asset')
  expect(fallback).toHaveBeenCalledOnce()
  api.close()
})

it('rejects malformed or cancelled responses without replaying the request', async () => {
  const port = new Port(), api = new AndroidNativeApi(port), controller = new AbortController()
  const response = api.request(new Request('https://appassets.androidplatform.net/api/applications', { method: 'POST', signal: controller.signal }))
  await vi.waitFor(() => expect(port.sent.at(-1)?.type).toBe('end'))
  const id = port.sent[0].id
  controller.abort()
  await expect(response).rejects.toMatchObject({ name: 'AbortError' })
  expect(port.sent.filter(item => item.type === 'start')).toHaveLength(1)
  expect(port.sent.at(-1)).toMatchObject({ type: 'cancel', id })
  const invalid = api.request(new Request('https://appassets.androidplatform.net/api/health'))
  await vi.waitFor(() => expect(port.sent.filter(item => item.type === 'start')).toHaveLength(2))
  const next = port.sent.filter(item => item.type === 'start')[1].id
  port.reply({ type: 'response', id: next, status: 200, headers: [], parts: 1 })
  port.reply({ type: 'chunk', id: next, index: 2, data: 'dGVzdA==' })
  await expect(invalid).rejects.toThrow('Invalid response')
  api.close()
})
