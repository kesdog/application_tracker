import { request } from './api'

/** Local hosts open the OS browser; its first request establishes OAuth cookies. */
export async function openDefaultBrowserSignIn(provider: 'google' | 'chatgpt', options: { capabilities?: string[]; account?: string | null } = {}) {
  const result = await request<{ browser_opened: boolean }>('/api/connections/browser/start', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider, ...options }),
  })
  return result.browser_opened
}
