/** Connections API adapter. */
import type { AgentPermissions, AgentSettings, AgentTokenCreated, AgentConnectionInfo, IntegrationStatus, GoogleCapability, GoogleConnection, GoogleClientSetup } from './types'
import { request } from './client'

export function getConnections(): Promise<{ google: GoogleConnection }> { return request('/api/connections') }

export function getGoogleClientSetup(): Promise<GoogleClientSetup> { return request('/api/connections/google/setup') }

export function saveGoogleClientSetup(data: { client_id: string; client_secret?: string; login_subjects?: string }): Promise<GoogleClientSetup> { return request('/api/connections/google/setup', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }) }

export function startGoogle(capabilities: GoogleCapability[]): Promise<{ authorization_url: string; expires_in: number }> {
  return request('/api/connections/google/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ capabilities }) })
}

export function disconnectGoogle(): Promise<GoogleConnection> { return request('/api/connections/google/disconnect', { method: 'POST' }) }

export function testGoogleDrive(recovery_key: string): Promise<{ verified: boolean; deleted: boolean; message: string }> {
  return request('/api/connections/google/drive-test', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ recovery_key }) })
}

export function getAgentSettings(): Promise<AgentSettings> { return request('/api/settings/agent') }

export function getAgentConnectionInfo(): Promise<AgentConnectionInfo> { return request('/api/settings/agent/connection') }

export function regenerateAgentToken(): Promise<AgentTokenCreated> { return request('/api/settings/agent/token', { method: 'POST' }) }

export function saveAgentPermissions(permissions: AgentPermissions): Promise<AgentSettings> {
  return request('/api/settings/agent/permissions', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(permissions) })
}

export function getIntegrationStatus(): Promise<IntegrationStatus> { return request('/api/integrations') }
