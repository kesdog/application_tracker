/** Client API adapter. */
import { t, errorText } from '../i18n'
import { browserSession } from '../auth'

export function writeChild<T>(applicationId: string, kind: string, data: unknown, itemId?: string): Promise<T> {
  return request(`/api/applications/${encodeURIComponent(applicationId)}/${kind}${itemId ? `/${encodeURIComponent(itemId)}` : ''}`, {
    method: itemId ? 'PATCH' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  })
}

export class ApiRequestError extends Error {
  constructor(message: string, readonly code?: string, readonly retryAfter?: number | null) { super(message) }
}

export async function request<T>(path: string, options: RequestInit = {}, timeoutMs = 8000): Promise<T> {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await fetch(path, { ...browserSession.withHeaders(options), signal: controller.signal, cache: 'no-store' })
    if (!response.ok) {
      if (response.status === 401) browserSession.expire()
      const body = await response.json().catch(() => null)
      const detail = body?.detail
      const message = Array.isArray(detail)
        ? detail.map((error: { msg: string }) => errorText(error.msg)).join('. ')
        : typeof detail === 'string' ? detail : t("Request failed ({p0})", { p0: response.status })
      throw new ApiRequestError(message, body?.code, body?.retry_after)
    }
    if (response.status === 204) return undefined as T
    return await response.json() as T
  } finally {
    clearTimeout(timeout)
  }
}
