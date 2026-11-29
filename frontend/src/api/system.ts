/** System API adapter. */
import type { Health, DashboardData } from './types'
import { request } from './client'
import { t } from '../i18n'

export function getDashboard(): Promise<DashboardData> { return request('/api/dashboard') }

export async function getHealth(): Promise<Health> {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 5000)
  try {
    const response = await fetch('/api/health', { signal: controller.signal, cache: 'no-store' })
    if (!response.ok) throw new Error(t("Health check failed ({p0})", { p0: response.status }))
    const body: unknown = await response.json()
    if (typeof body !== 'object' || body === null ||
        !('status' in body) || body.status !== 'ok' ||
        !('version' in body) || typeof body.version !== 'string' || !body.version ||
        !('database' in body) || body.database !== 'connected') {
      throw new Error(t("Unexpected health response"))
    }
    return body as Health
  } finally {
    clearTimeout(timeout)
  }
}
