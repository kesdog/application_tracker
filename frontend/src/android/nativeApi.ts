/** Binary-safe in-process transport for the Android workspace host.
 *
 * The native side must expose this port only to the trusted top-level app origin.
 * The protocol carries no credentials to a network address. Requests are never
 * retried automatically: an aborted write may already have completed.
 */
export interface AndroidMessagePort {
  postMessage(message: string): void
  onmessage: ((event: MessageEvent<string>) => void) | null
}
interface Pending {
  resolve: (response: Response) => void
  reject: (error: Error) => void
  signal?: AbortSignal
  abort?: () => void
  status?: number
  headers?: [string, string][]
  chunks: string[]
  expected?: number
}
const CHUNK = 64 * 1024
const MAX_REQUEST = 24 * 1024 * 1024
const MAX_RESPONSE_PARTS = 1400 // Approximately 64 MiB after base64 decoding.

function encode(bytes: Uint8Array): string {
  let binary = ''
  for (let offset = 0; offset < bytes.length; offset += 16384) binary += String.fromCharCode(...bytes.subarray(offset, offset + 16384))
  return btoa(binary)
}
function decode(encoded: string): Uint8Array<ArrayBuffer> {
  const binary = atob(encoded), result = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index++) result[index] = binary.charCodeAt(index)
  return result
}

export class AndroidNativeApi {
  private readonly pending = new Map<string, Pending>()
  constructor(private readonly port: AndroidMessagePort) {
    port.onmessage = event => this.receive(event.data)
  }
  private finish(id: string): Pending | undefined {
    const item = this.pending.get(id)
    if (item?.abort) item.signal?.removeEventListener('abort', item.abort)
    this.pending.delete(id)
    return item
  }
  private receive(raw: string) {
    let message: any
    try { message = JSON.parse(raw) } catch { return }
    if (!message || typeof message.id !== 'string') return
    const item = this.pending.get(message.id)
    if (!item) return
    const fail = () => this.finish(message.id)?.reject(new Error('Invalid response from Android workspace'))
    if (message.type === 'error') { this.finish(message.id)?.reject(new Error('Android workspace request failed. Its result may be unknown.')); return }
    if (message.type === 'response') {
      if (item.expected !== undefined || !Number.isInteger(message.status) || message.status < 200 || message.status > 599 ||
          !Number.isInteger(message.parts) || message.parts < 0 || message.parts > MAX_RESPONSE_PARTS || !Array.isArray(message.headers) ||
          !message.headers.every((row: unknown) => Array.isArray(row) && row.length === 2 && row.every(value => typeof value === 'string'))) { fail(); return }
      item.status = message.status; item.expected = message.parts; item.headers = message.headers
    } else if (message.type === 'chunk') {
      if (item.expected === undefined || message.index !== item.chunks.length || item.chunks.length >= item.expected ||
          typeof message.data !== 'string' || message.data.length > CHUNK) { fail(); return }
      item.chunks.push(message.data)
    } else if (message.type === 'end') {
      if (item.expected === undefined || item.chunks.length !== item.expected || item.status === undefined) { fail(); return }
      try {
        const bytes = decode(item.chunks.join(''))
        const response = new Response([204, 205, 304].includes(item.status) ? null : bytes, { status: item.status, headers: item.headers })
        this.finish(message.id)?.resolve(response)
      } catch { fail() }
    } else fail()
  }
  async request(request: Request): Promise<Response> {
    if (request.signal.aborted) throw new DOMException('Request aborted', 'AbortError')
    const url = new URL(request.url)
    const body = request.body ? new Uint8Array(await request.arrayBuffer()) : new Uint8Array()
    if (body.length > MAX_REQUEST) throw new Error('Request exceeds the Android workspace size limit')
    const encoded = encode(body), parts = Math.ceil(encoded.length / CHUNK), id = crypto.randomUUID()
    return new Promise((resolve, reject) => {
      const item: Pending = { resolve, reject, signal: request.signal, chunks: [] }
      item.abort = () => {
        if (!this.finish(id)) return
        try { this.port.postMessage(JSON.stringify({ type: 'cancel', id })) } catch { /* The host may already be gone. */ }
        reject(new DOMException('Request aborted; its result may be unknown', 'AbortError'))
      }
      this.pending.set(id, item)
      request.signal.addEventListener('abort', item.abort, { once: true })
      if (request.signal.aborted) { item.abort(); return }
      try {
        this.port.postMessage(JSON.stringify({ type: 'start', id, method: request.method, target: url.pathname + url.search,
          contentType: request.headers.get('content-type') ?? '', parts }))
        for (let index = 0; index < parts; index++) this.port.postMessage(JSON.stringify({ type: 'chunk', id, index, data: encoded.slice(index * CHUNK, (index + 1) * CHUNK) }))
        this.port.postMessage(JSON.stringify({ type: 'end', id }))
      } catch { this.finish(id); reject(new Error('Android workspace is unavailable')) }
    })
  }
  close() {
    this.port.onmessage = null
    for (const id of [...this.pending.keys()]) this.finish(id)?.reject(new Error('Android workspace closed; request results may be unknown'))
  }
}

/** Forward only same-origin API requests; static assets and other origins use the browser. */
export function androidFetch(api: AndroidNativeApi, origin: string, fallback: typeof fetch): typeof fetch {
  return async (input, init) => {
    const request = new Request(input instanceof Request ? input : new URL(input, origin), init)
    const url = new URL(request.url)
    if (url.origin !== origin || !url.pathname.startsWith('/api/')) return fallback(request)
    return api.request(request)
  }
}

let installed = false
/** Activate only for the locally bundled Android origin and its injected port. */
export function installAndroidApi(target: Window = window): boolean {
  const port = (target as Window & { trackerAndroid?: AndroidMessagePort }).trackerAndroid
  if (target.location.origin !== 'https://appassets.androidplatform.net' || !port || typeof port.postMessage !== 'function') return false
  const api = new AndroidNativeApi(port), request = androidFetch(api, target.location.origin, target.fetch.bind(target))
  target.fetch = async (input, init) => {
    const response = await request(input, init)
    const url = new URL(input instanceof Request ? input.url : input, target.location.origin)
    const method = (init?.method ?? (input instanceof Request ? input.method : 'GET')).toUpperCase()
    if (response.ok && url.origin === target.location.origin && url.pathname.startsWith('/api/applications') && !['GET', 'HEAD'].includes(method)) {
      const applicationId = url.pathname.match(/^\/api\/applications\/([^/]+)/)?.[1] ?? null
      target.dispatchEvent(new CustomEvent('tracker:invalidate', { detail: { topic: 'application.updated', application_id: applicationId } }))
    }
    return response
  }
  installed = true
  return true
}
export function isAndroidWorkspace(): boolean { return installed }
