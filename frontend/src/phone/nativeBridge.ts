/** Origin-restricted APK services. Tokens and provider keys never enter sync. */
import type { TokenResponse, TokenRequestOptions } from './core/auth'
interface NativePort { postMessage(value: string): void; onmessage: ((event: MessageEvent<string>) => void) | null }
const pending = new Map<string, { resolve(value: any): void; reject(error: Error): void; timer: ReturnType<typeof setTimeout> }>()
let bound: NativePort | undefined
function port() { return (window as Window & { trackerPhoneNative?: NativePort }).trackerPhoneNative }
export function hasNativeServices() { return Boolean(port()) }
export function nativeCall<T>(operation: string, values: Record<string, unknown> = {}, timeout = 120000): Promise<T> {
  const bridge = port()
  if (!bridge) return Promise.reject(new Error('This action requires the Android app.'))
  if (bound !== bridge) {
    bound = bridge
    bridge.onmessage = event => {
      try {
        const response = JSON.parse(event.data), entry = pending.get(response.id)
        if (!entry) return
        clearTimeout(entry.timer); pending.delete(response.id)
        if (response.error) entry.reject(new Error(response.error)); else entry.resolve(response.result)
      } catch { /* Ignore malformed native responses. */ }
    }
  }
  return new Promise((resolve, reject) => {
    const id = crypto.randomUUID(), timer = setTimeout(() => { pending.delete(id); reject(new Error('The request timed out. Try again.')) }, timeout)
    pending.set(id, { resolve, reject, timer }); bridge.postMessage(JSON.stringify({ id, operation, ...values }))
  })
}
export const nativeGoogleToken = (_clientId: string, _scopes: readonly string[], options?: TokenRequestOptions) => nativeCall<TokenResponse>('google', { login_hint: options?.loginHint ?? '', select_account: options?.prompt !== '' })
export const invalidateNativeGoogleToken = (token: string) => { void nativeCall('google-clear', { token }).catch(() => {}) }
